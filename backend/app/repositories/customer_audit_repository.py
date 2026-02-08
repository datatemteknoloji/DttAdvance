from sqlalchemy.orm import Session
from sqlalchemy import or_, cast, String, func
from typing import List, Optional
from datetime import datetime
import re
from app.models.customer_audit import CustomerAuditLog
from app.models.user import User, UserRole


class CustomerAuditRepository:
    def __init__(self, db: Session):
        self.db = db
    
    def get_all(
        self,
        skip: int = 0,
        limit: int = 100,
        user_id: Optional[int] = None,
        action: Optional[str] = None,
        resource_type: Optional[str] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        username_search: Optional[str] = None,
        details_search: Optional[str] = None,
    ) -> List[CustomerAuditLog]:
        query = self.db.query(CustomerAuditLog).outerjoin(User, CustomerAuditLog.user_id == User.id)
        
        if user_id:
            query = query.filter(CustomerAuditLog.user_id == user_id)
        if action:
            # Basit case-insensitive arama (ilike zaten case-insensitive)
            # Boşlukları ve özel karakterleri normalize et
            # Arama terimini normalize et: boşlukları ve tireleri alt çizgiye çevir, küçük harfe çevir
            normalized_search = re.sub(r'[\s\-_]+', '_', action.lower().strip('_'))
            # Veritabanındaki değeri de normalize et ve karşılaştır
            # Hem normalize edilmiş hem de orijinal arama terimi ile ara
            normalized_db = func.lower(func.replace(func.replace(CustomerAuditLog.action, ' ', '_'), '-', '_'))
            query = query.filter(
                or_(
                    normalized_db.ilike(f'%{normalized_search}%'),
                    func.lower(CustomerAuditLog.action).ilike(f'%{normalized_search}%'),
                    CustomerAuditLog.action.ilike(f'%{action}%')
                )
            )
        if resource_type:
            # Basit case-insensitive arama (ilike zaten case-insensitive)
            # Boşlukları ve özel karakterleri normalize et
            # Arama terimini normalize et: boşlukları ve tireleri alt çizgiye çevir, küçük harfe çevir
            normalized_search = re.sub(r'[\s\-_]+', '_', resource_type.lower().strip('_'))
            # Veritabanındaki değeri de normalize et ve karşılaştır
            # Hem normalize edilmiş hem de orijinal arama terimi ile ara
            normalized_db = func.lower(func.replace(func.replace(CustomerAuditLog.resource_type, ' ', '_'), '-', '_'))
            query = query.filter(
                or_(
                    normalized_db.ilike(f'%{normalized_search}%'),
                    func.lower(CustomerAuditLog.resource_type).ilike(f'%{normalized_search}%'),
                    CustomerAuditLog.resource_type.ilike(f'%{resource_type}%')
                )
            )
        if start_date:
            query = query.filter(CustomerAuditLog.timestamp >= start_date)
        if end_date:
            query = query.filter(CustomerAuditLog.timestamp <= end_date)
        # Username araması: "User" kolonunda görünen değere göre ara
        # "User" kolonu: log.user.username VEYA details['username'] gösterir
        # Arama da aynı mantıkla yapılmalı
        # SQL filtresini kullanmıyoruz çünkü details['username'] kontrolü Python'da yapılacak
        
        # Diğer filtreleri uygula ve logları çek
        logs = query.order_by(CustomerAuditLog.timestamp.desc()).all()
        
        # Python tarafında username_search için "User" kolonunda görünen değere göre arama yap
        # "User" kolonu gösterimi ile aynı mantık:
        # - Eğer log.user varsa → log.user.username gösterilir
        # - Eğer log.user yoksa ama details['username'] varsa → details['username'] gösterilir
        # Arama da aynı mantıkla yapılmalı
        if username_search:
            search_term = username_search.lower()
            filtered_logs = []
            for log in logs:
                match_found = False
                
                # "User" kolonu gösterimi ile aynı mantık
                # Eğer log.user varsa, sadece log.user.username kontrol et
                if hasattr(log, 'user') and log.user:
                    if search_term in log.user.username.lower():
                        match_found = True
                # Eğer log.user yoksa ama details['username'] varsa, sadece details['username'] kontrol et
                elif not match_found:
                    details = log.get_details() if hasattr(log, 'get_details') else (log.details or {})
                    if isinstance(details, dict) and 'username' in details:
                        details_username = str(details.get('username', '')).lower()
                        if search_term in details_username:
                            match_found = True
                
                if match_found:
                    filtered_logs.append(log)
            logs = filtered_logs
        
        # Python tarafında details araması yap (şifrelenmiş alanlar için)
        # Details search tüm details içinde arama yapar
        if details_search:
            search_term = details_search.lower()
            filtered_logs = []
            for log in logs:
                # Details araması: decrypt edilmiş details'i kontrol et
                details = log.get_details() if hasattr(log, 'get_details') else (log.details or {})
                details_str = str(details).lower()
                if search_term in details_str:
                    filtered_logs.append(log)
            logs = filtered_logs
        
        # Pagination
        return logs[skip:skip + limit]
    
    def get_by_id(self, log_id: int) -> Optional[CustomerAuditLog]:
        return self.db.query(CustomerAuditLog).filter(CustomerAuditLog.id == log_id).first()


