"""
Docs Routes
Endpoints for generating and downloading PDF documentation
"""
from fastapi import APIRouter, HTTPException, status, Query
from fastapi.responses import Response
from typing import Literal

from app.services.pdf_service import PDFService
from app.core.logging import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/docs", tags=["documentation"])


@router.get("/sso-setup")
async def get_sso_documentation(
    lang: Literal["tr", "en"] = Query(default="tr", description="Language: tr or en")
):
    """
    Download SSO setup documentation as PDF.
    
    This endpoint is publicly accessible (no auth required) 
    so users can access it from the login page.
    """
    pdf_service = PDFService()
    
    if not pdf_service.is_available():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="PDF generation is not available. WeasyPrint is not installed."
        )
    
    try:
        pdf_content = pdf_service.generate_sso_documentation(lang)
        
        filename = f"SSO_Kurulum_Rehberi.pdf" if lang == "tr" else "SSO_Setup_Guide.pdf"
        
        return Response(
            content=pdf_content,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Content-Type": "application/pdf"
            }
        )
    except Exception as e:
        logger.error(f"Failed to generate SSO documentation: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate PDF documentation"
        )


@router.get("/mfa-setup")
async def get_mfa_documentation(
    lang: Literal["tr", "en"] = Query(default="tr", description="Language: tr or en")
):
    """
    Download MFA setup documentation as PDF.
    
    This endpoint is publicly accessible (no auth required) 
    so users can access it during MFA setup.
    """
    pdf_service = PDFService()
    
    if not pdf_service.is_available():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="PDF generation is not available. WeasyPrint is not installed."
        )
    
    try:
        pdf_content = pdf_service.generate_mfa_documentation(lang)
        
        filename = f"MFA_Kurulum_Rehberi.pdf" if lang == "tr" else "MFA_Setup_Guide.pdf"
        
        return Response(
            content=pdf_content,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Content-Type": "application/pdf"
            }
        )
    except Exception as e:
        logger.error(f"Failed to generate MFA documentation: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate PDF documentation"
        )


@router.get("/sso-admin-setup")
async def get_sso_admin_documentation(
    lang: Literal["tr", "en"] = Query(default="tr", description="Language: tr or en")
):
    """
    Download SSO admin setup documentation as PDF.
    
    This endpoint is for administrators who need to configure SSO on AD and Linux servers.
    """
    pdf_service = PDFService()
    
    if not pdf_service.is_available():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="PDF generation is not available. WeasyPrint is not installed."
        )
    
    try:
        pdf_content = pdf_service.generate_sso_admin_documentation(lang)
        
        filename = f"SSO_Admin_Kurulum_Rehberi.pdf" if lang == "tr" else "SSO_Admin_Setup_Guide.pdf"
        
        return Response(
            content=pdf_content,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Content-Type": "application/pdf"
            }
        )
    except Exception as e:
        logger.error(f"Failed to generate SSO admin documentation: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate PDF documentation"
        )


@router.get("/general-setup-guide")
async def get_general_setup_guide(
    lang: Literal["tr", "en"] = Query(default="tr", description="Language: tr or en")
):
    """
    Download general setup and user guide as PDF.
    
    This endpoint provides comprehensive documentation about the application,
    including system requirements, port requirements, and usage guides for all features.
    """
    pdf_service = PDFService()
    
    if not pdf_service.is_available():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="PDF generation is not available. WeasyPrint is not installed."
        )
    
    try:
        pdf_content = pdf_service.generate_general_setup_guide(lang)
        
        filename = f"Genel_Kurulum_ve_Kullanim_Rehberi.pdf" if lang == "tr" else "General_Setup_and_User_Guide.pdf"
        
        return Response(
            content=pdf_content,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Content-Type": "application/pdf"
            }
        )
    except Exception as e:
        logger.error(f"Failed to generate general setup guide: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate PDF documentation"
        )


@router.get("/status")
async def get_docs_status():
    """Check if PDF documentation generation is available"""
    pdf_service = PDFService()
    
    return {
        "pdf_available": pdf_service.is_available(),
        "available_docs": [
            {"id": "general-setup-guide", "name_tr": "Genel Kurulum ve Kullanım Rehberi", "name_en": "General Setup and User Guide"},
            {"id": "sso-setup", "name_tr": "SSO Kurulum Rehberi", "name_en": "SSO Setup Guide"},
            {"id": "sso-admin-setup", "name_tr": "SSO Admin Kurulum Rehberi", "name_en": "SSO Admin Setup Guide"},
            {"id": "mfa-setup", "name_tr": "MFA Kurulum Rehberi", "name_en": "MFA Setup Guide"}
        ]
    }

