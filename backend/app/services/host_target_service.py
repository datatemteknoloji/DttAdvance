from typing import Any, Iterable, List, Optional, Set
from sqlalchemy.orm import Session
from app.models.vm import VM
from app.models.ad_user import ADUser
from app.models.ad_group import ADGroup
from app.models.user import User
from app.models.host_target import HostTarget
from app.repositories.host_target_repository import (
    HostTargetRepository,
    ADUserHostTargetRepository,
    ADGroupHostTargetRepository,
    LocalGroupHostTargetRepository,
)
from app.repositories.ad_repository import ADUserRepository
from app.repositories.ad_group_repository import ADGroupRepository
from app.core.logging import get_logger


logger = get_logger(__name__)


class HostTargetService:
    """VM tag'lerinden host target üretimi ve IAM atamaları için servis."""

    @staticmethod
    def named_target_strings_from_local_user_host_rels(rels: Optional[Iterable[Any]]) -> Set[str]:
        """UserHostTarget ilişkilerinden isim kümesi (yalnızca local kullanıcı / admin IAM yardımı)."""
        names: Set[str] = set()
        for rel in rels or []:
            ht = getattr(rel, "host_target", None)
            if ht is not None and getattr(ht, "name", None):
                names.add(ht.name)
        return names

    @staticmethod
    def ad_group_host_target_name_set(group: ADGroup) -> Set[str]:
        """AD grubuna atanmış host target isimleri (ADGroupHostTarget ilişkilerinden)."""
        return HostTargetService.named_target_strings_from_local_user_host_rels(
            getattr(group, "host_targets", None),
        )

    def __init__(self, db: Session):
        self.db = db
        self.host_target_repo = HostTargetRepository(db)
        self.user_target_repo = ADUserHostTargetRepository(db)
        self.group_target_repo = ADGroupHostTargetRepository(db)
        self.local_group_target_repo = LocalGroupHostTargetRepository(db)
        self.ad_user_repo = ADUserRepository(db)
        self.ad_group_repo = ADGroupRepository(db)

    @staticmethod
    def _extract_target_names_from_tags(tags: Iterable[dict]) -> Set[str]:
        """VM.tags JSON alanından host target isimlerini üret.

        Şu anki format: [{"key": "...", "value": "..."}]
        - key ve value varsa: "key=value"
        - sadece key varsa: "key"
        - sadece value varsa: "value"
        """
        result: Set[str] = set()
        if not tags:
            return result

        for t in tags:
            try:
                key = (t.get("key") or "").strip()
                value = (t.get("value") or "").strip()
                if key and value:
                    result.add(f"{key}={value}")
                elif key:
                    result.add(key)
                elif value:
                    result.add(value)
            except Exception:
                # Beklenmeyen formatları sessizce yoksay
                continue
        return result

    def sync_host_targets_from_vms(self, vms: Iterable[VM]) -> None:
        """Verilen VM listesinde kullanılan tüm tag'lerden HostTarget kayıtlarını üret."""
        all_names: Set[str] = set()
        for vm in vms:
            names = self._extract_target_names_from_tags(vm.tags or [])
            if names:
                all_names.update(names)

        if not all_names:
            logger.info("No host targets found in VM tags during sync; skipping host_targets update")
            return

        created_targets = self.host_target_repo.ensure_targets(all_names)
        logger.info(
            "host_targets_synced_from_vms",
            total_names=len(all_names),
            total_targets=len(created_targets),
        )

    # ===== User / Group assignment helpers =====

    def assign_targets_to_user(self, ad_user_id: int, target_names: List[str]) -> List[HostTarget]:
        """Bir AD kullanıcıya host target seti ata (mevcutlara ekler, silmez)."""
        targets = self.host_target_repo.ensure_targets(target_names)
        self.user_target_repo.add_targets(ad_user_id, targets)
        logger.info(
            "host_targets_assigned_to_user",
            ad_user_id=ad_user_id,
            targets=[t.name for t in targets],
        )
        return targets

    def remove_target_from_user(self, ad_user_id: int, target_name: str) -> bool:
        target = self.host_target_repo.get_by_name(target_name)
        if not target:
            return False
        removed = self.user_target_repo.remove_target(ad_user_id, target.id)
        if removed:
            logger.info(
                "host_target_removed_from_user",
                ad_user_id=ad_user_id,
                target=target_name,
            )
        return removed

    def assign_targets_to_group(self, ad_group_id: int, target_names: List[str]) -> List[HostTarget]:
        targets = self.host_target_repo.ensure_targets(target_names)
        self.group_target_repo.add_targets(ad_group_id, targets)
        logger.info(
            "host_targets_assigned_to_group",
            ad_group_id=ad_group_id,
            targets=[t.name for t in targets],
        )
        return targets

    def remove_target_from_group(self, ad_group_id: int, target_name: str) -> bool:
        target = self.host_target_repo.get_by_name(target_name)
        if not target:
            return False
        removed = self.group_target_repo.remove_target(ad_group_id, target.id)
        if removed:
            logger.info(
                "host_target_removed_from_group",
                ad_group_id=ad_group_id,
                target=target_name,
            )
        return removed

    def assign_targets_to_local_group(self, local_group_id: int, target_names: List[str]) -> List[HostTarget]:
        targets = self.host_target_repo.ensure_targets(target_names)
        self.local_group_target_repo.add_targets(local_group_id, targets)
        logger.info(
            "host_targets_assigned_to_local_group",
            local_group_id=local_group_id,
            targets=[t.name for t in targets],
        )
        return targets

    def remove_target_from_local_group(self, local_group_id: int, target_name: str) -> bool:
        target = self.host_target_repo.get_by_name(target_name)
        if not target:
            return False
        removed = self.local_group_target_repo.remove_target(local_group_id, target.id)
        if removed:
            logger.info(
                "host_target_removed_from_local_group",
                local_group_id=local_group_id,
                target=target_name,
            )
        return removed

    def get_local_group_targets(self, local_group_id: int) -> List[HostTarget]:
        return self.local_group_target_repo.get_targets_for_group(local_group_id)

    def clear_local_group_host_rbac(self, local_group_id: int) -> None:
        """Grup rolü NONE vb. durumlarda: gruba atanmış tüm host target + grup host function satırını kaldırır."""
        from app.models.host_permissions import LocalGroupHostPermissions

        self.local_group_target_repo.delete_all_for_group(local_group_id)
        row = (
            self.db.query(LocalGroupHostPermissions)
            .filter(LocalGroupHostPermissions.local_group_id == local_group_id)
            .first()
        )
        if row:
            self.db.delete(row)
            self.db.commit()

    def clear_ad_group_host_rbac(self, ad_group_id: int) -> None:
        """AD grup rolü NONE vb. durumlarda: gruba atanmış host target + grup host function satırını kaldırır."""
        from app.models.host_permissions import ADGroupHostPermissions

        self.group_target_repo.delete_all_for_group(ad_group_id)
        row = (
            self.db.query(ADGroupHostPermissions)
            .filter(ADGroupHostPermissions.ad_group_id == ad_group_id)
            .first()
        )
        if row:
            self.db.delete(row)
            self.db.commit()

    @staticmethod
    def merged_local_group_host_target_names(user: User) -> Set[str]:
        """Doğrudan kullanıcı hedefi yokken kullanılan: üye olunan local grupların host target isim birleşimi."""
        group_names: Set[str] = set()
        for group in user.local_groups or []:
            for rel in group.host_targets or []:
                if rel.host_target and rel.host_target.name:
                    group_names.add(rel.host_target.name)
        return group_names

    @staticmethod
    def excluded_inherited_host_target_names_from_user(user: User) -> Set[str]:
        out: Set[str] = set()
        for rel in getattr(user, "host_target_exclusions", None) or []:
            ht = getattr(rel, "host_target", None)
            if ht is not None and getattr(ht, "name", None):
                out.add(ht.name)
        return out

    def get_effective_host_targets_for_local_user(self, user: User) -> Set[str]:
        """AD kullanıcı kuralı ile aynı: doğrudan hedef varsa sadece o; yoksa local grup hedeflerinin birleşimi."""
        direct_names: Set[str] = set()
        if user.host_targets and len(user.host_targets) > 0:
            for rel in user.host_targets:
                if rel.host_target and rel.host_target.name:
                    direct_names.add(rel.host_target.name)
            return direct_names
        group_names = self.merged_local_group_host_target_names(user)
        return group_names - self.excluded_inherited_host_target_names_from_user(user)

    def get_user_targets(self, ad_user_id: int) -> List[HostTarget]:
        """Get all host targets assigned to a user"""
        return self.user_target_repo.get_targets_for_user(ad_user_id)

    def get_group_targets(self, ad_group_id: int) -> List[HostTarget]:
        """Get all host targets assigned to a group"""
        return self.group_target_repo.get_targets_for_group(ad_group_id)

    def get_effective_host_targets_for_ad_user(self, ad_user: ADUser) -> Set[str]:
        """
        Kullanıcının etkin host target setini döndür.

        Kural:
        - Kullanıcıya doğrudan atanmış host target varsa (boş liste bile olsa),
          sadece bu target'lar geçerli kabul edilir, grup bazlı target'lar
          bu kullanıcı için dikkate alınmaz.
        - Kullanıcıya doğrudan hiçbir host target atanmadıysa (None veya hiç atama yapılmamışsa),
          üye olduğu gruplardan gelen host target'ların birleşimi kullanılır.
        """
        direct_names: Set[str] = set()

        # Doğrudan user'a atanmış target'lar
        # ad_user.host_targets None ise veya boş liste ise, bu bir atama yapılmadığı anlamına gelir
        if ad_user.host_targets is not None:
            # Atama yapılmış (boş liste bile olsa), sadece direct target'ları döndür
            for rel in ad_user.host_targets:
                if rel.host_target and rel.host_target.name:
                    direct_names.add(rel.host_target.name)
            return direct_names

        # Kullanıcıya hiç atama yapılmamışsa (None), grup target'larını kullan
        group_names: Set[str] = set()
        for group in ad_user.groups or []:
            for rel in group.host_targets or []:
                if rel.host_target and rel.host_target.name:
                    group_names.add(rel.host_target.name)

        return group_names





