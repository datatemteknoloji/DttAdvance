from sqlalchemy.orm import Session, joinedload
from typing import Optional, List, Dict, Any, Set
from datetime import datetime, timezone, timedelta
from app.models.user import User, UserRole, UserType
from app.models.iam_settings import IAMSettings
from app.models.local_group import LocalGroup
from app.models.ad_group import ADGroupRole
from app.models.user_host_target import UserHostTarget
from app.models.user_host_target_exclusion import UserHostTargetExclusion
from app.models.host_target import LocalGroupHostTarget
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
        is_unlimited_access: bool = False,
        access_expires_at: Optional[datetime] = None,
        group_names: Optional[List[str]] = None,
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

        # Local admin: always unlimited (no expiry)
        if role == UserRole.ADMIN:
            is_unlimited_access = True
            access_expires_at = None

        if not is_unlimited_access:
            if access_expires_at is None:
                raise ValueError("Access expiration date is required for limited local users")
            if access_expires_at.tzinfo is None:
                access_expires_at = access_expires_at.replace(tzinfo=timezone.utc)
            if access_expires_at <= datetime.now(timezone.utc):
                raise ValueError("Access expiration date must be in the future")

        # Create user
        user = User(
            username=username,
            hashed_password=get_password_hash(password),
            role=role,
            user_type=UserType.LOCAL,
            is_active=True,
            is_unlimited_access=is_unlimited_access,
            access_expires_at=None if is_unlimited_access else access_expires_at,
        )

        # Handle email encryption
        if email:
            user.encrypted_email = encrypt_secret(email)

        user = self.user_repo.create(user)
        self._sync_local_user_groups(user, group_names or [])
        user = (
            self.db.query(User)
            .options(joinedload(User.local_groups))
            .filter(User.id == user.id)
            .first()
        )
        merged = UserService.merge_local_intended_role_with_groups(role, user.local_groups)
        if merged != user.role:
            old_r = user.role
            user.role = merged
            if merged == UserRole.NONE and old_r != UserRole.NONE:
                self._clear_local_user_host_targets_and_permissions(user.id)
        if user.role == UserRole.ADMIN:
            user.is_unlimited_access = True
            user.access_expires_at = None
        self.db.commit()
        self.db.refresh(user)
        logger.info(f"Local user created: {username} (id: {user.id})")
        return user

    def update_local_user(
        self,
        user_id: int,
        username: Optional[str] = None,
        email: Optional[str] = None,
        role: Optional[UserRole] = None,
        is_active: Optional[bool] = None,
        is_unlimited_access: Optional[bool] = None,
        access_expires_at: Optional[datetime] = None,
        group_names: Optional[List[str]] = None,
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
            if role == UserRole.ADMIN:
                user.is_unlimited_access = True
                user.access_expires_at = None

            # If role changed to NONE, clear host targets, permissions, and inherited exclusions
            if role == UserRole.NONE and old_role != UserRole.NONE:
                self._clear_local_user_host_targets_and_permissions(user_id)
                self.db.commit()
                logger.info(
                    f"Cleared host targets, permissions, and exclusions for local user: "
                    f"{user.username} (id: {user_id}) - role changed to NONE",
                )

        # Local users are always active (is_active field is not used for local users)
        # But we keep it for compatibility
        if is_active is not None:
            user.is_active = is_active

        if is_unlimited_access is not None:
            if user.role == UserRole.ADMIN:
                user.is_unlimited_access = True
                user.access_expires_at = None
            else:
                user.is_unlimited_access = is_unlimited_access
                if is_unlimited_access:
                    user.access_expires_at = None
                elif access_expires_at is None and user.access_expires_at is None:
                    raise ValueError("Access expiration date is required for limited local users")

        if access_expires_at is not None:
            if access_expires_at.tzinfo is None:
                access_expires_at = access_expires_at.replace(tzinfo=timezone.utc)
            now = datetime.now(timezone.utc)
            old_ae = user.access_expires_at
            if old_ae is not None and old_ae.tzinfo is None:
                old_ae = old_ae.replace(tzinfo=timezone.utc)
            # Allow keeping an already-expired date unchanged (other fields edited); new date must be future
            if access_expires_at <= now:
                if old_ae is None or abs((access_expires_at - old_ae).total_seconds()) > 2:
                    raise ValueError("Access expiration date must be in the future")
            user.access_expires_at = access_expires_at

        if user.user_type == UserType.LOCAL and not user.is_unlimited_access and not user.access_expires_at:
            raise ValueError("Access expiration date is required for limited local users")

        user = self.user_repo.update(user)
        if group_names is not None:
            intended_merge_role = user.role
            self._sync_local_user_groups(user, group_names)
            user = (
                self.db.query(User)
                .options(joinedload(User.local_groups))
                .filter(User.id == user_id)
                .first()
            )
            if not user:
                return None
            merged = UserService.merge_local_intended_role_with_groups(
                intended_merge_role,
                user.local_groups,
            )
            old_r = user.role
            if merged != user.role:
                user.role = merged
                if merged == UserRole.NONE and old_r != UserRole.NONE:
                    self._clear_local_user_host_targets_and_permissions(user_id)
            if user.role == UserRole.ADMIN:
                user.is_unlimited_access = True
                user.access_expires_at = None
            self.db.commit()
            self.db.refresh(user)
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
            self._delete_orphan_local_groups()
        return deleted

    @staticmethod
    def get_purge_grace_days(db: Session) -> int:
        row = (
            db.query(IAMSettings)
            .filter(IAMSettings.key == "local_user_expire_purge_grace_days")
            .first()
        )
        if row:
            v = row.get_typed_value()
            if isinstance(v, int) and v >= 1:
                return min(v, 3650)
        return 7

    def _delete_orphan_local_groups(self) -> int:
        """Remove local groups that have no members after a user was deleted."""
        removed = 0
        for g in self.db.query(LocalGroup).all():
            if not g.users:
                self.db.delete(g)
                removed += 1
        if removed:
            self.db.commit()
            logger.info(f"Removed {removed} empty local group(s)")
        return removed

    def list_local_users_pending_purge_within_hours(self, hours: int = 24) -> List[Dict[str, Any]]:
        """Local users locked (expired) whose purge time falls within the next `hours` (for admin alerts)."""
        grace = self.get_purge_grace_days(self.db)
        now = datetime.now(timezone.utc)
        end = now + timedelta(hours=hours)
        out: List[Dict[str, Any]] = []
        users = (
            self.db.query(User)
            .filter(
                User.user_type == UserType.LOCAL,
                User.is_unlimited_access.is_(False),
                User.access_expires_at.isnot(None),
            )
            .all()
        )
        for u in users:
            ae = u.access_expires_at
            if ae is None:
                continue
            if ae.tzinfo is None:
                ae = ae.replace(tzinfo=timezone.utc)
            purge_at = ae + timedelta(days=grace)
            if purge_at > now and purge_at <= end:
                out.append(
                    {
                        "id": u.id,
                        "username": u.username,
                        "access_expires_at": ae.isoformat(),
                        "purge_at": purge_at.isoformat(),
                    }
                )
        return out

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
        self._remove_local_user_host_target_exclusions_for_host_ids(
            user_id, {t.id for t in targets},
        )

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

    def load_local_user_for_host_rbac(self, user_id: int) -> Optional[User]:
        """Local kullanıcıyı doğrudan / grup host hedefleri ile eager-load eder."""
        return (
            self.db.query(User)
            .options(
                joinedload(User.host_targets).joinedload(UserHostTarget.host_target),
                joinedload(User.host_target_exclusions).joinedload(
                    UserHostTargetExclusion.host_target
                ),
                joinedload(User.host_permissions),
                joinedload(User.local_groups)
                .joinedload(LocalGroup.host_targets)
                .joinedload(LocalGroupHostTarget.host_target),
            )
            .filter(User.id == user_id, User.user_type == UserType.LOCAL)
            .first()
        )

    def _remove_local_user_host_target_exclusions_for_host_ids(
        self, user_id: int, host_target_ids: Set[int],
    ) -> None:
        if not host_target_ids:
            return
        deleted = (
            self.db.query(UserHostTargetExclusion)
            .filter(
                UserHostTargetExclusion.user_id == user_id,
                UserHostTargetExclusion.host_target_id.in_(host_target_ids),
            )
            .delete(synchronize_session=False)
        )
        if deleted:
            self.db.commit()

    def add_local_user_host_target_exclusion(self, user_id: int, target_name: str) -> None:
        """Grup mirası bir hedefi kullanıcı bazında gizle (grup kaydı değişmez). Yalnızca doğrudan hedefi olmayan local kullanıcı."""
        from app.services.host_target_service import HostTargetService

        user = self.load_local_user_for_host_rbac(user_id)
        if not user or user.user_type != UserType.LOCAL:
            raise ValueError("User not found")
        if user.host_targets and len(user.host_targets) > 0:
            raise ValueError(
                "Inherited host target exclusions apply only when the user has no direct host targets",
            )
        tn = (target_name or "").strip()
        if not tn:
            raise ValueError("target_name is required")
        merged = HostTargetService.merged_local_group_host_target_names(user)
        if tn not in merged:
            raise ValueError("Host target is not inherited from a local group")
        ht = self.host_target_repo.get_by_name(tn)
        if not ht:
            raise ValueError(f"Unknown host target: {tn}")
        exists = (
            self.db.query(UserHostTargetExclusion)
            .filter(
                UserHostTargetExclusion.user_id == user_id,
                UserHostTargetExclusion.host_target_id == ht.id,
            )
            .first()
        )
        if exists:
            return
        self.db.add(UserHostTargetExclusion(user_id=user_id, host_target_id=ht.id))
        self.db.commit()

    def remove_local_user_host_target_exclusion(self, user_id: int, target_name: str) -> bool:
        user = self.user_repo.get_by_id(user_id)
        if not user or user.user_type != UserType.LOCAL:
            raise ValueError("User not found")
        tn = (target_name or "").strip()
        ht = self.host_target_repo.get_by_name(tn)
        if not ht:
            return False
        deleted = (
            self.db.query(UserHostTargetExclusion)
            .filter(
                UserHostTargetExclusion.user_id == user_id,
                UserHostTargetExclusion.host_target_id == ht.id,
            )
            .delete(synchronize_session=False)
        )
        if deleted:
            self.db.commit()
        return bool(deleted)

    def get_effective_local_user_host_target_names(self, user: User) -> Set[str]:
        from app.services.host_target_service import HostTargetService

        return HostTargetService(self.db).get_effective_host_targets_for_local_user(user)

    def merge_local_group_host_permissions_for_user(self, user: User) -> Dict[str, bool]:
        """Doğrudan kullanıcı hedefi yokken: yalnızca efektif hedef kümesine hâlâ katkısı olan grupların OR birleşimi."""
        from app.models.host_permissions import LocalGroupHostPermissions
        from app.services.host_target_service import HostTargetService

        hts = HostTargetService(self.db)
        effective_names = hts.get_effective_host_targets_for_local_user(user)
        if not effective_names:
            return {
                "console_permission": False,
                "power_permission": False,
                "iso_permission": False,
                "snapshot_permission": False,
            }

        console_permission = False
        power_permission = False
        iso_permission = False
        snapshot_permission = False
        for g in user.local_groups or []:
            group_names = HostTargetService.named_target_strings_from_local_user_host_rels(
                g.host_targets,
            )
            if not group_names or not (group_names & effective_names):
                continue
            row = (
                self.db.query(LocalGroupHostPermissions)
                .filter(LocalGroupHostPermissions.local_group_id == g.id)
                .first()
            )
            if row:
                console_permission = console_permission or row.console_permission
                power_permission = power_permission or row.power_permission
                iso_permission = iso_permission or row.iso_permission
                snapshot_permission = snapshot_permission or row.snapshot_permission
        up = getattr(user, "host_permissions", None)
        if up is not None:
            console_permission = console_permission or bool(up.console_permission)
            power_permission = power_permission or bool(up.power_permission)
            iso_permission = iso_permission or bool(up.iso_permission)
            snapshot_permission = snapshot_permission or bool(up.snapshot_permission)
        if effective_names and not (
            console_permission or power_permission or iso_permission or snapshot_permission
        ):
            console_permission = True
        return {
            "console_permission": console_permission,
            "power_permission": power_permission,
            "iso_permission": iso_permission,
            "snapshot_permission": snapshot_permission,
        }

    def get_resolved_local_user_host_permissions(self, user_id: int) -> Dict[str, bool]:
        """Admin görünümü: doğrudan hedef varsa kullanıcı satırı; yoksa (efektif hedef boş değilse) grup birleşimi."""
        from app.services.host_target_service import HostTargetService

        user = self.load_local_user_for_host_rbac(user_id)
        if not user:
            raise ValueError("Local user not found")
        effective = HostTargetService(self.db).get_effective_host_targets_for_local_user(user)
        if not effective:
            return {
                "console_permission": False,
                "power_permission": False,
                "iso_permission": False,
                "snapshot_permission": False,
            }
        if user.host_targets and len(user.host_targets) > 0:
            return self.get_user_host_permissions(user_id)
        return self.merge_local_group_host_permissions_for_user(user)

    def get_local_customer_effective_access_for_vm_tags(
        self,
        user_id: int,
        vm_tag_target_names: Set[str],
    ) -> Optional[Dict[str, bool]]:
        """Local customer: VM tag hedefleri ∩ efektif hedef boş değilse çözümlenmiş host function bayrakları."""
        user = self.load_local_user_for_host_rbac(user_id)
        if not user or user.user_type != UserType.LOCAL:
            return None
        from app.services.host_target_service import HostTargetService

        hts = HostTargetService(self.db)
        effective = hts.get_effective_host_targets_for_local_user(user)
        if not vm_tag_target_names or not (vm_tag_target_names & effective):
            return None
        if user.host_targets and len(user.host_targets) > 0:
            return self.get_user_host_permissions(user_id)
        return self.merge_local_group_host_permissions_for_user(user)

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

        user = self.load_local_user_for_host_rbac(user_id)
        if not user:
            raise ValueError("User not found")

        if user.user_type != UserType.LOCAL:
            raise ValueError("Only local users can have VM permissions")

        host_target_names = self.get_effective_local_user_host_target_names(user)
        if user.host_targets and len(user.host_targets) > 0:
            host_perms = self.get_user_host_permissions(user_id)
        else:
            host_perms = self.merge_local_group_host_permissions_for_user(user)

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

    def cleanup_expired_local_users(self) -> int:
        """Delete local users after access expiry + purge grace days (Settings / IAM)."""
        grace = self.get_purge_grace_days(self.db)
        now = datetime.now(timezone.utc)
        candidates = (
            self.db.query(User)
            .filter(
                User.user_type == UserType.LOCAL,
                User.is_unlimited_access.is_(False),
                User.access_expires_at.isnot(None),
            )
            .all()
        )
        deleted_count = 0
        for user in candidates:
            ae = user.access_expires_at
            if ae.tzinfo is None:
                ae = ae.replace(tzinfo=timezone.utc)
            purge_at = ae + timedelta(days=grace)
            if purge_at <= now:
                if self.delete_local_user(user.id):
                    deleted_count += 1
        return deleted_count

    @staticmethod
    def highest_user_role_from_local_groups(groups: Optional[List[LocalGroup]]) -> UserRole:
        """ADMIN > CUSTOMER > NONE — AD grup rolü önceliği ile aynı."""
        if not groups:
            return UserRole.NONE
        has_customer = False
        for g in groups:
            gr = getattr(g, "group_role", None) or ADGroupRole.NONE
            if gr == ADGroupRole.ADMIN:
                return UserRole.ADMIN
            if gr == ADGroupRole.CUSTOMER:
                has_customer = True
        if has_customer:
            return UserRole.CUSTOMER
        return UserRole.NONE

    @staticmethod
    def merge_local_intended_role_with_groups(
        intended: UserRole,
        groups: Optional[List[LocalGroup]],
    ) -> UserRole:
        """Grup rolü ile formda seçilen rolü birleştir (ADMIN > CUSTOMER > NONE).

        Grup NONE iken kullanıcıya ADMIN seçilmişse ADMIN kalır; grup daha yüksek rol veriyorsa o geçerli olur.
        """
        from_groups = UserService.highest_user_role_from_local_groups(groups)
        rank = {UserRole.NONE: 0, UserRole.CUSTOMER: 1, UserRole.ADMIN: 2}
        return intended if rank[intended] >= rank[from_groups] else from_groups

    def _clear_local_user_host_targets_and_permissions(self, user_id: int) -> None:
        existing_targets = self.user_host_target_repo.get_for_user(user_id)
        for rel in existing_targets:
            self.db.delete(rel)
        permissions = self.user_host_permissions_repo.get_for_user(user_id)
        if permissions:
            self.db.delete(permissions)
        self.db.query(UserHostTargetExclusion).filter(
            UserHostTargetExclusion.user_id == user_id,
        ).delete(synchronize_session=False)

    def recalculate_local_user_role_from_local_groups(self, user_id: int, *, do_commit: bool = True) -> None:
        """Üyenin tüm local gruplarına göre users.role güncellenir (AD update_group_role ile aynı fikir)."""
        user = (
            self.db.query(User)
            .options(joinedload(User.local_groups))
            .filter(User.id == user_id, User.user_type == UserType.LOCAL)
            .first()
        )
        if not user or user.user_type == UserType.ROOT or user.username == "root":
            return
        old_role = user.role
        new_role = self.highest_user_role_from_local_groups(user.local_groups)
        if new_role == old_role:
            return
        user.role = new_role
        if new_role == UserRole.NONE and old_role != UserRole.NONE:
            self._clear_local_user_host_targets_and_permissions(user_id)
        if do_commit:
            self.db.commit()
            self.db.refresh(user)
        logger.info(
            "local_user_role_recalculated_from_groups",
            user_id=user_id,
            username=user.username,
            old_role=old_role.value,
            new_role=new_role.value,
        )

    def _sync_local_user_groups(self, user: User, group_names: List[str]) -> None:
        if user.user_type != UserType.LOCAL:
            return

        normalized_names: List[str] = []
        seen = set()
        for raw_name in group_names:
            name = (raw_name or "").strip()
            if not name:
                continue
            lowered = name.lower()
            if lowered in seen:
                continue
            seen.add(lowered)
            normalized_names.append(name)

        if len(normalized_names) > 1:
            raise ValueError(
                "A local user may belong to at most one local group.",
            )

        target_groups: List[LocalGroup] = []
        for group_name in normalized_names:
            existing = self.db.query(LocalGroup).filter(LocalGroup.name.ilike(group_name)).first()
            if existing:
                target_groups.append(existing)
                continue
            created = LocalGroup(name=group_name)
            self.db.add(created)
            self.db.flush()
            target_groups.append(created)

        user.local_groups = target_groups
        self.db.commit()
        self.db.refresh(user)
        self._delete_orphan_local_groups()


