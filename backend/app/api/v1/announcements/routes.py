from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime
from app.core.database import get_db
from app.core.dependencies import get_current_user, get_current_admin
from app.models.announcement import Announcement
from app.models.announcement_read import AnnouncementRead
from app.models.user import User
from app.core.logging import get_logger
from app.api.websocket.connection_manager import connection_manager
from app.services.email_service import EmailService

router = APIRouter()
logger = get_logger(__name__)


class AnnouncementCreate(BaseModel):
    title: str
    content: str
    is_active: bool = True


class AnnouncementUpdate(BaseModel):
    title: Optional[str] = None
    content: Optional[str] = None
    is_active: Optional[bool] = None


class AnnouncementResponse(BaseModel):
    id: int
    title: str
    content: str
    is_active: bool
    created_at: datetime
    updated_at: Optional[datetime]
    created_by: Optional[str]

    class Config:
        from_attributes = True


@router.get("/announcements", response_model=List[AnnouncementResponse])
async def get_announcements(
    active_only: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Aktif duyuruları getir (customer için)"""
    query = db.query(Announcement)
    if active_only:
        query = query.filter(Announcement.is_active == True)
    announcements = query.order_by(Announcement.created_at.desc()).all()
    return announcements


@router.get("/announcements/all", response_model=List[AnnouncementResponse])
async def get_all_announcements(
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin)
):
    """Tüm duyuruları getir (admin için)"""
    announcements = db.query(Announcement).order_by(Announcement.created_at.desc()).all()
    return announcements


@router.get("/announcements/{announcement_id}", response_model=AnnouncementResponse)
async def get_announcement(
    announcement_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Tek bir duyuruyu getir"""
    announcement = db.query(Announcement).filter(Announcement.id == announcement_id).first()
    if not announcement:
        raise HTTPException(status_code=404, detail="Announcement not found")
    return announcement


@router.post("/announcements", response_model=AnnouncementResponse, status_code=status.HTTP_201_CREATED)
async def create_announcement(
    announcement: AnnouncementCreate,
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin)
):
    """Yeni duyuru oluştur (admin only)"""
    db_announcement = Announcement(
        title=announcement.title,
        content=announcement.content,
        is_active=announcement.is_active,
        created_by=current_admin.username
    )
    db.add(db_announcement)
    db.commit()
    db.refresh(db_announcement)
    logger.info(f"Announcement created: {db_announcement.id} by {current_admin.username}")
    
    # WebSocket ile tüm kullanıcılara bildir
    announcement_data = {
        "id": db_announcement.id,
        "title": db_announcement.title,
        "content": db_announcement.content,
        "is_active": db_announcement.is_active,
        "created_at": db_announcement.created_at.isoformat() if db_announcement.created_at else None,
        "updated_at": db_announcement.updated_at.isoformat() if db_announcement.updated_at else None,
        "created_by": db_announcement.created_by,
    }
    
    # Tüm aktif kullanıcılara broadcast yap
    for username in connection_manager.active_connections.keys():
        await connection_manager.broadcast_to_user(
            username,
            "announcement_created",
            announcement_data
        )
    
    # E-posta bildirimi gönder (async olarak, hata durumunda işlemi engellemesin)
    try:
        email_service = EmailService(db)
        email_service.send_notification_email(
            notification_type="announcement_created",
            context={
                "announcement_id": db_announcement.id,
                "announcement_title": db_announcement.title,  # Template'de kullanılan key
                "announcement_content": db_announcement.content,  # Template'de kullanılan key
                "published_at": db_announcement.created_at.strftime("%Y-%m-%d %H:%M:%S") if db_announcement.created_at else "N/A",  # Template'de kullanılan key
                "created_by": db_announcement.created_by,
                "created_at": db_announcement.created_at.isoformat() if db_announcement.created_at else None,
                "is_active": db_announcement.is_active
            }
        )
    except Exception as e:
        logger.error(f"Failed to send announcement email notification: {e}", exc_info=True)
        # E-posta hatası duyuru oluşturmayı engellemesin
    
    return db_announcement


@router.put("/announcements/{announcement_id}", response_model=AnnouncementResponse)
async def update_announcement(
    announcement_id: int,
    announcement: AnnouncementUpdate,
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin)
):
    """Duyuruyu güncelle (admin only)"""
    db_announcement = db.query(Announcement).filter(Announcement.id == announcement_id).first()
    if not db_announcement:
        raise HTTPException(status_code=404, detail="Announcement not found")
    
    if announcement.title is not None:
        db_announcement.title = announcement.title
    if announcement.content is not None:
        db_announcement.content = announcement.content
    if announcement.is_active is not None:
        db_announcement.is_active = announcement.is_active
    
    db.commit()
    db.refresh(db_announcement)
    logger.info(f"Announcement updated: {announcement_id} by {current_admin.username}")
    
    # WebSocket ile tüm kullanıcılara bildir
    announcement_data = {
        "id": db_announcement.id,
        "title": db_announcement.title,
        "content": db_announcement.content,
        "is_active": db_announcement.is_active,
        "created_at": db_announcement.created_at.isoformat() if db_announcement.created_at else None,
        "updated_at": db_announcement.updated_at.isoformat() if db_announcement.updated_at else None,
        "created_by": db_announcement.created_by,
    }
    
    # Tüm aktif kullanıcılara broadcast yap
    for username in connection_manager.active_connections.keys():
        await connection_manager.broadcast_to_user(
            username,
            "announcement_updated",
            announcement_data
        )
    
    return db_announcement


@router.delete("/announcements/{announcement_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_announcement(
    announcement_id: int,
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin)
):
    """Duyuruyu sil (admin only)"""
    db_announcement = db.query(Announcement).filter(Announcement.id == announcement_id).first()
    if not db_announcement:
        raise HTTPException(status_code=404, detail="Announcement not found")
    
    announcement_id_to_delete = db_announcement.id
    
    # Önce ilgili AnnouncementRead kayıtlarını sil (CASCADE çalışmıyor)
    db.query(AnnouncementRead).filter(AnnouncementRead.announcement_id == announcement_id).delete()
    
    # Sonra announcement'ı sil
    db.delete(db_announcement)
    db.commit()
    logger.info(f"Announcement deleted: {announcement_id_to_delete} by {current_admin.username}")
    
    # WebSocket ile tüm kullanıcılara bildir
    for username in connection_manager.active_connections.keys():
        await connection_manager.broadcast_to_user(
            username,
            "announcement_deleted",
            {"id": announcement_id_to_delete}
        )
    
    return None


@router.get("/announcements/unread/count")
async def get_unread_announcement_count(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Okunmamış duyuru sayısını getir (customer için)"""
    # Aktif duyuruları al
    active_announcements = db.query(Announcement).filter(Announcement.is_active == True).all()
    
    # Kullanıcının okuduğu duyuru ID'lerini al
    read_announcement_ids = set(
        db.query(AnnouncementRead.announcement_id)
        .filter(AnnouncementRead.username == current_user.username)
        .all()
    )
    read_ids = {row[0] for row in read_announcement_ids}
    
    # Okunmamış duyuru sayısını hesapla
    unread_count = sum(1 for ann in active_announcements if ann.id not in read_ids)
    
    return {"count": unread_count}


@router.post("/announcements/{announcement_id}/mark-read")
async def mark_announcement_read(
    announcement_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Duyuruyu okundu olarak işaretle"""
    # Duyurunun var olup olmadığını kontrol et
    announcement = db.query(Announcement).filter(Announcement.id == announcement_id).first()
    if not announcement:
        raise HTTPException(status_code=404, detail="Announcement not found")
    
    # Zaten okunmuş mu kontrol et
    existing_read = db.query(AnnouncementRead).filter(
        AnnouncementRead.announcement_id == announcement_id,
        AnnouncementRead.username == current_user.username
    ).first()
    
    if not existing_read:
        # Okunma kaydı oluştur
        read_record = AnnouncementRead(
            announcement_id=announcement_id,
            username=current_user.username
        )
        db.add(read_record)
        db.commit()
        logger.info(f"Announcement {announcement_id} marked as read by {current_user.username}")
    
    return {"success": True}


@router.post("/announcements/mark-all-read")
async def mark_all_announcements_read(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Tüm aktif duyuruları okundu olarak işaretle"""
    # Aktif duyuruları al
    active_announcements = db.query(Announcement).filter(Announcement.is_active == True).all()
    
    # Kullanıcının zaten okuduğu duyuru ID'lerini al
    read_announcement_ids = set(
        db.query(AnnouncementRead.announcement_id)
        .filter(AnnouncementRead.username == current_user.username)
        .all()
    )
    read_ids = {row[0] for row in read_announcement_ids}
    
    # Okunmamış duyuruları işaretle
    marked_count = 0
    for announcement in active_announcements:
        if announcement.id not in read_ids:
            read_record = AnnouncementRead(
                announcement_id=announcement.id,
                username=current_user.username
            )
            db.add(read_record)
            marked_count += 1
    
    if marked_count > 0:
        db.commit()
        logger.info(f"{marked_count} announcements marked as read by {current_user.username}")
    
    return {"success": True, "marked_count": marked_count}

