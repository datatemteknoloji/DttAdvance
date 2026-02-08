from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy.orm import joinedload
from pydantic import BaseModel
from typing import Optional, List
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.user import User
from app.models.ad_user import ADUser
from app.models.host_target import ADUserHostTarget
from app.models.host_permissions import ADUserHostPermissions
from app.repositories.ad_repository import ADUserRepository
from app.repositories.user_preference_repository import UserPreferenceRepository
from app.services.host_target_service import HostTargetService
from app.core.logging import get_logger

logger = get_logger(__name__)

router = APIRouter()


class HostTargetResponse(BaseModel):
    name: str
    
    class Config:
        from_attributes = True


class HostPermissionsResponse(BaseModel):
    can_console: bool
    can_power: bool
    can_iso: bool
    
    class Config:
        from_attributes = True


class ProfileResponse(BaseModel):
    # User info
    username: str
    email: Optional[str] = None
    display_name: Optional[str] = None
    user_principal_name: Optional[str] = None
    sam_account_name: Optional[str] = None
    distinguished_name: Optional[str] = None
    role: str
    is_active: bool
    
    # AD user specific
    is_ad_user: bool
    ad_user_id: Optional[int] = None
    
    # Host targets and permissions
    host_targets: List[str] = []
    host_permissions: Optional[HostPermissionsResponse] = None
    
    # Preferences
    language: Optional[str] = None  # 'tr' or 'en'
    theme_mode: Optional[str] = None  # 'light', 'dark', or 'system'
    items_per_page: Optional[int] = None  # VM list items per page (default: 20)
    
    class Config:
        from_attributes = True


class UserPreferenceUpdate(BaseModel):
    language: Optional[str] = None  # 'tr' or 'en'
    theme_mode: Optional[str] = None  # 'light', 'dark', or 'system'
    items_per_page: Optional[int] = None  # VM list items per page (default: 20)


@router.get("/me", response_model=ProfileResponse)
async def get_profile(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Get current user's profile information"""
    username = current_user.username
    
    # Check if AD user (ID > 1000000 indicates AD user)
    is_ad_user = current_user.id > 1000000
    ad_user_id = None
    ad_user = None
    
    # Get AD user details if applicable
    if is_ad_user:
        ad_user_id = current_user.id - 1000000
        ad_user_repo = ADUserRepository(db)
        ad_user = db.query(ADUser).options(
            joinedload(ADUser.host_targets).joinedload(ADUserHostTarget.host_target),
            joinedload(ADUser.host_permissions)
        ).filter(ADUser.id == ad_user_id).first()
    
    # Get user preferences
    pref_repo = UserPreferenceRepository(db)
    preference = pref_repo.get_by_username(username)
    
    # If not found and not AD user, try by user_id
    if not preference and not is_ad_user:
        preference = pref_repo.get_by_user_id(current_user.id)
    
    # Build response
    response_data = {
        "username": username,
        "email": current_user.get_email if not is_ad_user else None,
        "display_name": None,
        "user_principal_name": None,
        "sam_account_name": None,
        "distinguished_name": None,
        "role": current_user.role.value,
        "is_active": current_user.is_active,
        "is_ad_user": is_ad_user,
        "ad_user_id": ad_user_id,
        "host_targets": [],
        "host_permissions": None,
        "language": preference.language if preference else None,
        "theme_mode": preference.theme_mode if preference else None,
        "items_per_page": preference.items_per_page if preference else 20,
    }
    
    # Fill AD user details
    if ad_user:
        response_data["email"] = ad_user.get_email
        response_data["display_name"] = ad_user.get_display_name
        response_data["user_principal_name"] = ad_user.get_user_principal_name
        response_data["sam_account_name"] = ad_user.get_sam_account_name
        response_data["distinguished_name"] = ad_user.get_distinguished_name
        response_data["is_active"] = ad_user.is_active
        
        # Get host targets
        host_targets = []
        for rel in ad_user.host_targets or []:
            if rel.host_target and rel.host_target.name:
                host_targets.append(rel.host_target.name)
        response_data["host_targets"] = host_targets
        
        # Get host permissions
        if ad_user.host_permissions:
            response_data["host_permissions"] = HostPermissionsResponse(
                can_console=ad_user.host_permissions.console_permission,
                can_power=ad_user.host_permissions.power_permission,
                can_iso=ad_user.host_permissions.iso_permission,
            )
    
    return ProfileResponse(**response_data)


@router.put("/preferences", response_model=ProfileResponse)
async def update_preferences(
    preferences: UserPreferenceUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update current user's preferences"""
    username = current_user.username
    user_id = None if current_user.id > 1000000 else current_user.id
    
    # Validate language
    if preferences.language and preferences.language not in ['tr', 'en']:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid language. Must be 'tr' or 'en'"
        )
    
    # Validate theme_mode
    if preferences.theme_mode and preferences.theme_mode not in ['light', 'dark', 'system']:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid theme_mode. Must be 'light', 'dark', or 'system'"
        )
    
    # Validate items_per_page
    if preferences.items_per_page is not None:
        if preferences.items_per_page < 1 or preferences.items_per_page > 1000:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid items_per_page. Must be between 1 and 1000"
            )
    
    # Create or update preference
    pref_repo = UserPreferenceRepository(db)
    pref_repo.create_or_update(
        username=username,
        language=preferences.language,
        theme_mode=preferences.theme_mode,
        items_per_page=preferences.items_per_page,
        user_id=user_id
    )
    
    # Return updated profile
    return await get_profile(current_user=current_user, db=db)

