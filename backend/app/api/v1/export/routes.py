from fastapi import APIRouter, Depends, Response, HTTPException
from sqlalchemy.orm import Session
from typing import List, Optional
from pydantic import BaseModel
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.user import User
from app.services.vm_service import VMService
from app.services.export_service import ExportService
from app.core.audit import AuditService

router = APIRouter()


class ExportRequest(BaseModel):
    vm_ids: Optional[List[int]] = None
    columns: Optional[List[str]] = None
    sort_field: Optional[str] = None
    sort_order: Optional[str] = None
    search_term: Optional[str] = None


@router.post("/csv")
async def export_csv(
    request: ExportRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """CSV export with filters"""
    vm_service = VMService(db)
    
    # Get VMs based on IDs or all VMs
    if request.vm_ids:
        vms = [vm for vm in vm_service.get_all_vms(user=current_user) if vm.id in request.vm_ids]
        # Maintain sort order from frontend
        vm_dict = {vm.id: vm for vm in vms}
        vms = [vm_dict[vm_id] for vm_id in request.vm_ids if vm_id in vm_dict]
    else:
        vms = vm_service.get_all_vms(user=current_user)
    
    export_service = ExportService(db)
    csv_data = export_service.export_to_csv(vms, request.columns)
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="export_csv",
        resource_type="export",
        details={
            "format": "csv",
            "vm_count": len(vms),
            "filters": {
                "vm_ids": request.vm_ids,
                "columns": request.columns,
                "sort_field": request.sort_field,
                "sort_order": request.sort_order,
                "search_term": request.search_term,
            }
        },
    )
    
    return Response(
        content=csv_data.getvalue(),
        media_type="text/csv",
        headers={
            "Content-Disposition": "attachment; filename=vms.csv",
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


@router.post("/excel")
async def export_excel(
    request: ExportRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Excel export with filters"""
    vm_service = VMService(db)
    
    # Get VMs based on IDs or all VMs
    if request.vm_ids:
        vms = [vm for vm in vm_service.get_all_vms(user=current_user) if vm.id in request.vm_ids]
        # Maintain sort order from frontend
        vm_dict = {vm.id: vm for vm in vms}
        vms = [vm_dict[vm_id] for vm_id in request.vm_ids if vm_id in vm_dict]
    else:
        vms = vm_service.get_all_vms(user=current_user)
    
    export_service = ExportService(db)
    excel_data = export_service.export_to_excel(vms, request.columns)
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="export_excel",
        resource_type="export",
        details={
            "format": "xlsx",
            "vm_count": len(vms),
            "filters": {
                "vm_ids": request.vm_ids,
                "columns": request.columns,
                "sort_field": request.sort_field,
                "sort_order": request.sort_order,
                "search_term": request.search_term,
            }
        },
    )
    
    return Response(
        content=excel_data.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": "attachment; filename=vms.xlsx",
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


@router.post("/pdf")
async def export_pdf(
    request: ExportRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """PDF export with filters"""
    vm_service = VMService(db)
    
    # Get VMs based on IDs or all VMs
    if request.vm_ids:
        vms = [vm for vm in vm_service.get_all_vms(user=current_user) if vm.id in request.vm_ids]
        # Maintain sort order from frontend
        vm_dict = {vm.id: vm for vm in vms}
        vms = [vm_dict[vm_id] for vm_id in request.vm_ids if vm_id in vm_dict]
    else:
        vms = vm_service.get_all_vms(user=current_user)
    
    export_service = ExportService(db)
    pdf_data = export_service.export_to_pdf(vms, request.columns)
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="export_pdf",
        resource_type="export",
        details={
            "format": "pdf",
            "vm_count": len(vms),
            "filters": {
                "vm_ids": request.vm_ids,
                "columns": request.columns,
                "sort_field": request.sort_field,
                "sort_order": request.sort_order,
                "search_term": request.search_term,
            }
        },
    )
    
    return Response(
        content=pdf_data.getvalue(),
        media_type="application/pdf",
        headers={
            "Content-Disposition": "attachment; filename=vms.pdf",
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


@router.post("/word")
async def export_word(
    request: ExportRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Word export with filters"""
    vm_service = VMService(db)
    
    # Get VMs based on IDs or all VMs
    if request.vm_ids:
        vms = [vm for vm in vm_service.get_all_vms(user=current_user) if vm.id in request.vm_ids]
        # Maintain sort order from frontend
        vm_dict = {vm.id: vm for vm in vms}
        vms = [vm_dict[vm_id] for vm_id in request.vm_ids if vm_id in vm_dict]
    else:
        vms = vm_service.get_all_vms(user=current_user)
    
    export_service = ExportService(db)
    word_data = export_service.export_to_word(vms, request.columns)
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="export_word",
        resource_type="export",
        details={
            "format": "docx",
            "vm_count": len(vms),
            "filters": {
                "vm_ids": request.vm_ids,
                "columns": request.columns,
                "sort_field": request.sort_field,
                "sort_order": request.sort_order,
                "search_term": request.search_term,
            }
        },
    )
    
    return Response(
        content=word_data.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={
            "Content-Disposition": "attachment; filename=vms.docx",
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )
