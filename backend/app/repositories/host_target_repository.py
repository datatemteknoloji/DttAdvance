from typing import List, Optional, Iterable
from sqlalchemy.orm import Session
from app.models.host_target import HostTarget, ADUserHostTarget, ADGroupHostTarget, LocalGroupHostTarget
from app.models.user_host_target import UserHostTarget
from app.models.user_host_permissions import UserHostPermissions


class HostTargetRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_all(self) -> List[HostTarget]:
        return self.db.query(HostTarget).order_by(HostTarget.name).all()

    def get_by_id(self, target_id: int) -> Optional[HostTarget]:
        return self.db.query(HostTarget).filter(HostTarget.id == target_id).first()

    def get_by_name(self, name: str) -> Optional[HostTarget]:
        return self.db.query(HostTarget).filter(HostTarget.name == name).first()

    def get_or_create(self, name: str) -> HostTarget:
        target = self.get_by_name(name)
        if target:
            return target
        target = HostTarget(name=name)
        self.db.add(target)
        self.db.commit()
        self.db.refresh(target)
        return target

    def ensure_targets(self, names: Iterable[str]) -> List[HostTarget]:
        """Verilen isimler için HostTarget kayıtlarını garanti eder (varsa kullanır, yoksa oluşturur)."""
        unique_names = {n.strip() for n in names if n and n.strip()}
        if not unique_names:
            return []

        existing = (
            self.db.query(HostTarget)
            .filter(HostTarget.name.in_(list(unique_names)))
            .all()
        )
        existing_by_name = {t.name: t for t in existing}

        created: List[HostTarget] = []
        for name in unique_names:
            if name not in existing_by_name:
                target = HostTarget(name=name)
                self.db.add(target)
                created.append(target)

        if created:
            self.db.commit()
            for t in created:
                self.db.refresh(t)

        return list(existing_by_name.values()) + created


class ADUserHostTargetRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_for_user(self, ad_user_id: int) -> List[ADUserHostTarget]:
        return (
            self.db.query(ADUserHostTarget)
            .filter(ADUserHostTarget.ad_user_id == ad_user_id)
            .all()
        )

    def add_targets(self, ad_user_id: int, targets: List[HostTarget]) -> None:
        existing = {
            (rel.host_target_id)
            for rel in self.get_for_user(ad_user_id)
        }
        new_rels = []
        for t in targets:
            if t.id not in existing:
                rel = ADUserHostTarget(ad_user_id=ad_user_id, host_target_id=t.id)
                self.db.add(rel)
                new_rels.append(rel)
        if new_rels:
            self.db.commit()

    def remove_target(self, ad_user_id: int, host_target_id: int) -> bool:
        rel = (
            self.db.query(ADUserHostTarget)
            .filter(
                ADUserHostTarget.ad_user_id == ad_user_id,
                ADUserHostTarget.host_target_id == host_target_id,
            )
            .first()
        )
        if rel:
            self.db.delete(rel)
            self.db.commit()
            return True
        return False

    def get_targets_for_user(self, ad_user_id: int) -> List[HostTarget]:
        """Get all HostTarget objects assigned to a user"""
        from sqlalchemy.orm import joinedload
        rels = (
            self.db.query(ADUserHostTarget)
            .filter(ADUserHostTarget.ad_user_id == ad_user_id)
            .options(joinedload(ADUserHostTarget.host_target))
            .all()
        )
        return [rel.host_target for rel in rels if rel.host_target]

    def set_targets_for_ad_user(self, ad_user_id: int, target_names: List[str]) -> List[HostTarget]:
        """AD kullanıcıya doğrudan atanmış host target listesini verilen isimlerle bire bir eşitler (PUT diyalog)."""
        host_target_repo = HostTargetRepository(self.db)
        new_targets = host_target_repo.ensure_targets(target_names)
        new_target_ids = {t.id for t in new_targets}

        existing_rels = self.get_for_user(ad_user_id)
        existing_target_ids = {rel.host_target_id for rel in existing_rels}

        to_remove = existing_target_ids - new_target_ids
        for target_id in to_remove:
            self.remove_target(ad_user_id, target_id)

        to_add = new_target_ids - existing_target_ids
        targets_to_add = [t for t in new_targets if t.id in to_add]
        if targets_to_add:
            self.add_targets(ad_user_id, targets_to_add)

        return new_targets


class ADGroupHostTargetRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_for_group(self, ad_group_id: int) -> List[ADGroupHostTarget]:
        return (
            self.db.query(ADGroupHostTarget)
            .filter(ADGroupHostTarget.ad_group_id == ad_group_id)
            .all()
        )

    def add_targets(self, ad_group_id: int, targets: List[HostTarget]) -> None:
        existing = {
            (rel.host_target_id)
            for rel in self.get_for_group(ad_group_id)
        }
        new_rels = []
        for t in targets:
            if t.id not in existing:
                rel = ADGroupHostTarget(ad_group_id=ad_group_id, host_target_id=t.id)
                self.db.add(rel)
                new_rels.append(rel)
        if new_rels:
            self.db.commit()

    def remove_target(self, ad_group_id: int, host_target_id: int) -> bool:
        rel = (
            self.db.query(ADGroupHostTarget)
            .filter(
                ADGroupHostTarget.ad_group_id == ad_group_id,
                ADGroupHostTarget.host_target_id == host_target_id,
            )
            .first()
        )
        if rel:
            self.db.delete(rel)
            self.db.commit()
            return True
        return False

    def delete_all_for_group(self, ad_group_id: int) -> int:
        deleted = (
            self.db.query(ADGroupHostTarget)
            .filter(ADGroupHostTarget.ad_group_id == ad_group_id)
            .delete(synchronize_session=False)
        )
        if deleted:
            self.db.commit()
        return deleted

    def get_targets_for_group(self, ad_group_id: int) -> List[HostTarget]:
        """Get all HostTarget objects assigned to a group"""
        from sqlalchemy.orm import joinedload
        rels = (
            self.db.query(ADGroupHostTarget)
            .filter(ADGroupHostTarget.ad_group_id == ad_group_id)
            .options(joinedload(ADGroupHostTarget.host_target))
            .all()
        )
        return [rel.host_target for rel in rels if rel.host_target]

    def set_targets_for_ad_group(self, ad_group_id: int, target_names: List[str]) -> List[HostTarget]:
        """AD grubun host target listesini verilen isimlerle bire bir eşitler (PUT diyalog)."""
        host_target_repo = HostTargetRepository(self.db)
        new_targets = host_target_repo.ensure_targets(target_names)
        new_target_ids = {t.id for t in new_targets}

        existing_rels = self.get_for_group(ad_group_id)
        existing_target_ids = {rel.host_target_id for rel in existing_rels}

        to_remove = existing_target_ids - new_target_ids
        for target_id in to_remove:
            self.remove_target(ad_group_id, target_id)

        to_add = new_target_ids - existing_target_ids
        targets_to_add = [t for t in new_targets if t.id in to_add]
        if targets_to_add:
            self.add_targets(ad_group_id, targets_to_add)

        return new_targets


class LocalGroupHostTargetRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_for_group(self, local_group_id: int) -> List[LocalGroupHostTarget]:
        return (
            self.db.query(LocalGroupHostTarget)
            .filter(LocalGroupHostTarget.local_group_id == local_group_id)
            .all()
        )

    def add_targets(self, local_group_id: int, targets: List[HostTarget]) -> None:
        existing = {(rel.host_target_id) for rel in self.get_for_group(local_group_id)}
        new_rels = []
        for t in targets:
            if t.id not in existing:
                rel = LocalGroupHostTarget(local_group_id=local_group_id, host_target_id=t.id)
                self.db.add(rel)
                new_rels.append(rel)
        if new_rels:
            self.db.commit()

    def remove_target(self, local_group_id: int, host_target_id: int) -> bool:
        rel = (
            self.db.query(LocalGroupHostTarget)
            .filter(
                LocalGroupHostTarget.local_group_id == local_group_id,
                LocalGroupHostTarget.host_target_id == host_target_id,
            )
            .first()
        )
        if rel:
            self.db.delete(rel)
            self.db.commit()
            return True
        return False

    def delete_all_for_group(self, local_group_id: int) -> int:
        deleted = (
            self.db.query(LocalGroupHostTarget)
            .filter(LocalGroupHostTarget.local_group_id == local_group_id)
            .delete(synchronize_session=False)
        )
        if deleted:
            self.db.commit()
        return deleted

    def get_targets_for_group(self, local_group_id: int) -> List[HostTarget]:
        from sqlalchemy.orm import joinedload

        rels = (
            self.db.query(LocalGroupHostTarget)
            .filter(LocalGroupHostTarget.local_group_id == local_group_id)
            .options(joinedload(LocalGroupHostTarget.host_target))
            .all()
        )
        return [rel.host_target for rel in rels if rel.host_target]


class UserHostTargetRepository:
    """Repository for managing local user host targets"""
    
    def __init__(self, db: Session):
        self.db = db

    def get_for_user(self, user_id: int) -> List[UserHostTarget]:
        return (
            self.db.query(UserHostTarget)
            .filter(UserHostTarget.user_id == user_id)
            .all()
        )

    def add_targets(self, user_id: int, targets: List[HostTarget]) -> None:
        existing = {
            (rel.host_target_id)
            for rel in self.get_for_user(user_id)
        }
        new_rels = []
        for t in targets:
            if t.id not in existing:
                rel = UserHostTarget(user_id=user_id, host_target_id=t.id)
                self.db.add(rel)
                new_rels.append(rel)
        if new_rels:
            self.db.commit()

    def remove_target(self, user_id: int, host_target_id: int) -> bool:
        rel = (
            self.db.query(UserHostTarget)
            .filter(
                UserHostTarget.user_id == user_id,
                UserHostTarget.host_target_id == host_target_id,
            )
            .first()
        )
        if rel:
            self.db.delete(rel)
            self.db.commit()
            return True
        return False

    def get_targets_for_user(self, user_id: int) -> List[HostTarget]:
        """Get all HostTarget objects assigned to a local user"""
        from sqlalchemy.orm import joinedload
        rels = (
            self.db.query(UserHostTarget)
            .filter(UserHostTarget.user_id == user_id)
            .options(joinedload(UserHostTarget.host_target))
            .all()
        )
        return [rel.host_target for rel in rels if rel.host_target]

    def set_targets_for_user(self, user_id: int, target_names: List[str]) -> List[HostTarget]:
        """Replace all targets for a user with the given list"""
        # Get existing targets
        existing_rels = self.get_for_user(user_id)
        existing_target_ids = {rel.host_target_id for rel in existing_rels}
        
        # Get or create new targets
        host_target_repo = HostTargetRepository(self.db)
        new_targets = host_target_repo.ensure_targets(target_names)
        new_target_ids = {t.id for t in new_targets}
        
        # Remove targets that are not in the new list
        to_remove = existing_target_ids - new_target_ids
        for target_id in to_remove:
            self.remove_target(user_id, target_id)
        
        # Add new targets
        to_add = new_target_ids - existing_target_ids
        targets_to_add = [t for t in new_targets if t.id in to_add]
        if targets_to_add:
            self.add_targets(user_id, targets_to_add)
        
        return new_targets


class UserHostPermissionsRepository:
    """Repository for managing local user host permissions"""
    
    def __init__(self, db: Session):
        self.db = db

    def get_for_user(self, user_id: int) -> Optional[UserHostPermissions]:
        return (
            self.db.query(UserHostPermissions)
            .filter(UserHostPermissions.user_id == user_id)
            .first()
        )

    def get_or_create(self, user_id: int) -> UserHostPermissions:
        """Get existing permissions or create with defaults"""
        perms = self.get_for_user(user_id)
        if perms:
            return perms
        perms = UserHostPermissions(
            user_id=user_id,
            console_permission=True,
            power_permission=False,
            iso_permission=False,
        )
        self.db.add(perms)
        self.db.commit()
        self.db.refresh(perms)
        return perms

    def update_permissions(
        self,
        user_id: int,
        console_permission: bool,
        power_permission: bool,
        iso_permission: bool,
        snapshot_permission: bool,
    ) -> UserHostPermissions:
        """Update permissions for a user"""
        perms = self.get_or_create(user_id)
        perms.console_permission = console_permission
        perms.power_permission = power_permission
        perms.iso_permission = iso_permission
        perms.snapshot_permission = snapshot_permission
        self.db.commit()
        self.db.refresh(perms)
        return perms



