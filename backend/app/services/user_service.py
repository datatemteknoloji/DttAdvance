from sqlalchemy.orm import Session
from typing import Optional, List, Dict, Any
from app.models.user import User, UserRole, UserType
from app.repositories.user_repository import UserRepository
from app.repositories.ad_repository import ADUserRepository
from app.repositories.host_target_repository import (
    HostTargetRepository,
    UserHostTargetRepository,
    UserHostPermissionsRepository,
)
from app.core.security import get_password_hash, verify_password, encrypt_secret
from app.core.logging import get_logger

logger = get_logger(__name__)


class UserService:
    """Service for managing local users"""

    def __init__(self, db: Session):
        self.db = db
        self.user_repo = UserRepository(db)
        self.ad_user_repo = ADUserRepository(db)
        self.host_target_repo = HostTargetRepository(db)
        self.user_host_target_repo = UserHostTargetRepository(db)
        self.user_host_permissions_repo = UserHostPermissionsRepository(db)

    def create_local_user(
        self,
        username: str,
        password: str,
        role: Optional[UserRole] = None,
        email: Optional[str] = None,
    ) -> User:
        """Create a new local user (default role is NONE)"""
        # Check username uniqueness (both users and ad_users tables)
        existing_user = self.user_repo.get_by_username(username)
        if existing_user:
            raise ValueError(f"Username '{username}' already exists in users table")

        existing_ad_user = self.ad_user_repo.get_by_username(username)
        if existing_ad_user:
            raise ValueError(f"Username '{username}' already exists in AD users table")

        # Validate password
        if len(password) < 8:
            raise ValueError("Password must be at least 8 characters long")

        # Default role is NONE if not provided
        if role is None:
            role = UserRole.NONE

        # Create user
        user = User(
            username=username,
            hashed_password=get_password_hash(password),
            role=role,
            user_type=UserType.LOCAL,
            is_active=True,
        )

        # Handle email encryption
        if email:
            user.encrypted_email = encrypt_secret(email)

        user = self.user_repo.create(user)
        logger.info(f"Local user created: {username} (id: {user.id})")
        return user

    def update_local_user(
        self,
        user_id: int,
        username: Optional[str] = None,
        email: Optional[str] = None,
        role: Optional[UserRole] = None,
        is_active: Optional[bool] = None,
    ) -> Optional[User]:
        """Update local user details"""
        user = self.user_repo.get_by_id(user_id)
        if not user:
            return None

        # Root user is protected - cannot be modified (role, username)
        if user.user_type == UserType.ROOT or user.username == "root":
            if role is not None:
                raise ValueError("Root user role cannot be changed")
            if username and username != user.username:
                raise ValueError("Root user username cannot be changed")

        # Check if user is local
        if user.user_type != UserType.LOCAL:
            raise ValueError("Only local users can be updated through this method")

        # Check username uniqueness if changing
        if username and username != user.username:
            existing_user = self.user_repo.get_by_username(username)
            if existing_user and existing_user.id != user_id:
                raise ValueError(f"Username '{username}' already exists in users table")

            existing_ad_user = self.ad_user_repo.get_by_username(username)
            if existing_ad_user:
                raise ValueError(f"Username '{username}' already exists in AD users table")

            user.username = username

        if email is not None:
            if email:
                user.encrypted_email = encrypt_secret(email)
                user.email = None  # Clear deprecated field
            else:
                user.encrypted_email = None
                user.email = None

        old_role = user.role
        
        if role is not None:
            user.role = role
            
            # If role changed to NONE, clear host targets and permissions
            if role == UserRole.NONE and old_role != UserRole.NONE:
                # Clear host targets
                existing_targets = self.user_host_target_repo.get_for_user(user_id)
                for rel in existing_targets:
                    self.db.delete(rel)
                
                # Clear host permissions
                permissions = self.user_host_permissions_repo.get_for_user(user_id)
                if permissions:
                    self.db.delete(permissions)
                
                self.db.commit()
                logger.info(f"Cleared host targets and permissions for local user: {user.username} (id: {user_id}) - role changed to NONE")

        # Local users are always active (is_active field is not used for local users)
        # But we keep it for compatibility
        if is_active is not None:
            user.is_active = is_active

        user = self.user_repo.update(user)
        logger.info(f"Local user updated: {user.username} (id: {user_id})")
        return user

    def delete_local_user(self, user_id: int) -> bool:
        """Delete a local user"""
        user = self.user_repo.get_by_id(user_id)
        if not user:
            return False

        # Check if user is local
        if user.user_type != UserType.LOCAL:
            raise ValueError("Only local users can be deleted")

        # Root user cannot be deleted
        if user.user_type == UserType.ROOT or user.username == "root":
            raise ValueError("Root user cannot be deleted")

        username = user.username
        deleted = self.user_repo.delete(user_id)
        if deleted:
            logger.info(f"Local user deleted: {username} (id: {user_id})")
        return deleted

    def reset_password(self, user_id: int, new_password: str) -> bool:
        """Reset password for a local user (admin only)"""
        user = self.user_repo.get_by_id(user_id)
        if not user:
            return False

        # Check if user is local
        if user.user_type != UserType.LOCAL:
            raise ValueError("Only local users can have their password reset")

        # Validate password
        if len(new_password) < 8:
            raise ValueError("Password must be at least 8 characters long")

        user.hashed_password = get_password_hash(new_password)
        self.user_repo.update(user)
        logger.info(f"Password reset for local user: {user.username} (id: {user_id})")
        return True

    def update_role(self, user_id: int, role: UserRole) -> Optional[User]:
        """Update user role"""
        user = self.user_repo.get_by_id(user_id)
        if not user:
            return None

        if user.user_type != UserType.LOCAL:
            raise ValueError("Only local users can have their role updated through this method")

        user.role = role
        user = self.user_repo.update(user)
        logger.info(f"Role updated for local user: {user.username} (id: {user_id}) -> {role.value}")
        return user

    def get_user_host_targets(self, user_id: int) -> List[str]:
        """Get host target names for a local user"""
        targets = self.user_host_target_repo.get_targets_for_user(user_id)
        return [t.name for t in targets]

    def update_user_host_targets(self, user_id: int, target_names: List[str]) -> List[str]:
        """Update host targets for a local user.
        If user is CUSTOMER and targets are assigned, create default console permissions.
        """
        user = self.user_repo.get_by_id(user_id)
        if not user:
            raise ValueError("User not found")

        if user.user_type != UserType.LOCAL:
            raise ValueError("Only local users can have host targets assigned")

        targets = self.user_host_target_repo.set_targets_for_user(user_id, target_names)
        
        # If user is CUSTOMER and targets are assigned, create default console permissions
        if user.role == UserRole.CUSTOMER and targets:
            # Get or create permissions with default console permission
            perms = self.user_host_permissions_repo.get_for_user(user_id)
            if not perms:
                # Create default permissions (console=True, power=False, iso=False)
                perms = self.user_host_permissions_repo.get_or_create(user_id)
                logger.info(
                    f"Created default console permissions for local user: {user.username} (id: {user_id})"
                )
            elif not perms.console_permission:
                # Update to ensure console permission is enabled
                perms.console_permission = True
                self.db.commit()
                logger.info(
                    f"Enabled default console permissions for local user: {user.username} (id: {user_id})"
                )
        
        logger.info(
            f"Host targets updated for local user: {user.username} (id: {user_id})",
            targets=[t.name for t in targets],
        )
        return [t.name for t in targets]

    def get_user_host_permissions(self, user_id: int) -> Dict[str, bool]:
        """Get host permissions for a local user"""
        perms = self.user_host_permissions_repo.get_for_user(user_id)
        if not perms:
            # Return defaults
            return {
                "console_permission": True,
                "power_permission": False,
                "iso_permission": False,
                "snapshot_permission": False,
            }
        return {
            "console_permission": perms.console_permission,
            "power_permission": perms.power_permission,
            "iso_permission": perms.iso_permission,
            "snapshot_permission": perms.snapshot_permission,
        }

    def update_user_host_permissions(
        self,
        user_id: int,
        console_permission: bool,
        power_permission: bool,
        iso_permission: bool,
        snapshot_permission: bool,
    ) -> Dict[str, bool]:
        """Update host permissions for a local user"""
        user = self.user_repo.get_by_id(user_id)
        if not user:
            raise ValueError("User not found")

        if user.user_type != UserType.LOCAL:
            raise ValueError("Only local users can have host permissions assigned")

        perms = self.user_host_permissions_repo.update_permissions(
            user_id, console_permission, power_permission, iso_permission, snapshot_permission
        )
        logger.info(
            f"Host permissions updated for local user: {user.username} (id: {user_id})",
            console=console_permission,
            power=power_permission,
            iso=iso_permission,
            snapshot=snapshot_permission,
        )
        return {
            "console_permission": perms.console_permission,
            "power_permission": perms.power_permission,
            "iso_permission": perms.iso_permission,
            "snapshot_permission": perms.snapshot_permission,
        }

    def get_user_vm_permissions(self, user_id: int) -> Dict[str, Any]:
        """Get VM permissions for a local user (similar to AD users)"""
        from app.services.vm_service import VMService
        from app.models.vm import VM

        user = self.user_repo.get_by_id(user_id)
        if not user:
            raise ValueError("User not found")

        if user.user_type != UserType.LOCAL:
            raise ValueError("Only local users can have VM permissions")

        # Get host targets
        host_targets = self.get_user_host_targets(user_id)
        host_target_names = set(host_targets)

        # Get host permissions
        host_perms = self.get_user_host_permissions(user_id)

        # If user is admin, return all VMs
        if user.role == UserRole.ADMIN:
            return {
                "user_role": "admin",
                "message": "iam.adminHasAllAccess",
                "vms": [],
            }

        # If no host targets, return empty
        if not host_target_names:
            return {
                "user_role": user.role.value,
                "message": "iam.noHostTargetsAssigned",
                "vms": [],
            }

        # Get VMs that match host targets
        vm_service = VMService(self.db)
        all_vms = vm_service.get_all_vms()
        authorized_vms = []

        for vm in all_vms:
            vm_tags = vm.tags or []
            vm_target_names = set()
            for tag in vm_tags:
                key = (tag.get("key") or "").strip()
                value = (tag.get("value") or "").strip()
                if key and value:
                    vm_target_names.add(f"{key}={value}")
                elif key:
                    vm_target_names.add(key)
                elif value:
                    vm_target_names.add(value)

            # Check if VM has any matching host target
            if vm_target_names.intersection(host_target_names):
                # Get vCenter name (prefer vcenter_name, fallback to environment_name)
                vcenter_name = None
                if vm.vcenter:
                    vcenter_name = vm.vcenter.vcenter_name or vm.vcenter.environment_name
                
                authorized_vms.append({
                    "vm_id": vm.id,
                    "vm_name": vm.name,
                    "vcenter_name": vcenter_name,
                    "host_targets": list(vm_target_names.intersection(host_target_names)),
                    "console_permission": host_perms["console_permission"],
                    "power_permission": host_perms["power_permission"],
                    "iso_permission": host_perms["iso_permission"],
                    "snapshot_permission": host_perms["snapshot_permission"],
                })

        return {
            "user_role": user.role.value,
            "vms": authorized_vms,
        }


