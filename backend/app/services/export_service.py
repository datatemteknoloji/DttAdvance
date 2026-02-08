from sqlalchemy.orm import Session
from typing import List, Optional
from io import BytesIO
from app.models.vm import VM
from app.repositories.vm_repository import VMRepository
from app.models.user import User
import pandas as pd
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib import colors
from reportlab.lib.units import inch
from docx import Document
from app.core.logging import get_logger

logger = get_logger(__name__)


class ExportService:
    def __init__(self, db: Session):
        self.db = db
        self.vm_repo = VMRepository(db)
    
    def export_to_csv(self, vms: List[VM], columns: Optional[List[str]] = None) -> BytesIO:
        """CSV export with optional column selection"""
        column_map = {
            'name': 'Name',
            'vcenter_name': 'vCenter',
            'ip_address': 'IP Address',
            'tags': 'Tags',
            'power_state': 'Power State',
            'cpu_count': 'CPU',
            'memory_mb': 'Memory (MB)',
            'disk_total_gb': 'Disk Size (GB)',
            'os_version': 'OS Version',
            'vm_tools_version': 'VM Tools Version',
        }
        
        # Default columns if not specified
        if columns is None:
            columns = ['name', 'ip_address', 'power_state', 'cpu_count', 'memory_mb', 'os_version']
        
        data = []
        for vm in vms:
            row = {}
            for col in columns:
                if col == 'name':
                    row[column_map[col]] = vm.name
                elif col == 'vcenter_name':
                    vcenter_name = ""
                    if vm.vcenter:
                        vcenter_name = vm.vcenter.environment_name or vm.vcenter.hostname or ""
                    row[column_map[col]] = vcenter_name
                elif col == 'ip_address':
                    row[column_map[col]] = vm.get_ip_address or ""
                elif col == 'tags':
                    # Tags formatı: [{"key": "", "value": "ACompany"}, ...]
                    # Sadece value'ları virgülle ayırarak göster
                    if vm.tags and len(vm.tags) > 0:
                        tag_values = []
                        for tag in vm.tags:
                            if isinstance(tag, str):
                                tag_values.append(tag)
                            elif isinstance(tag, dict):
                                tag_value = tag.get('value') or tag.get('tag_name') or tag.get('name') or ''
                                if tag_value:
                                    tag_values.append(tag_value)
                        row[column_map[col]] = ', '.join(tag_values)
                    else:
                        row[column_map[col]] = ""
                elif col == 'power_state':
                    row[column_map[col]] = vm.power_state.value
                elif col == 'cpu_count':
                    row[column_map[col]] = vm.cpu_count
                elif col == 'memory_mb':
                    row[column_map[col]] = vm.memory_mb
                elif col == 'disk_total_gb':
                    disk_total_gb = (vm.vm_metadata or {}).get("disk_total_gb") if vm.vm_metadata else None
                    row[column_map[col]] = disk_total_gb if disk_total_gb is not None else ""
                elif col == 'os_version':
                    row[column_map[col]] = vm.os_version or ""
                elif col == 'vm_tools_version':
                    vm_tools_version = (vm.vm_metadata or {}).get("vm_tools_version") if vm.vm_metadata else None
                    row[column_map[col]] = vm_tools_version if vm_tools_version else "None"
            data.append(row)
        
        df = pd.DataFrame(data)
        output = BytesIO()
        df.to_csv(output, index=False, encoding='utf-8')
        output.seek(0)
        return output
    
    def export_to_excel(self, vms: List[VM], columns: Optional[List[str]] = None) -> BytesIO:
        """Excel export with optional column selection"""
        column_map = {
            'name': 'Name',
            'vcenter_name': 'vCenter',
            'ip_address': 'IP Address',
            'tags': 'Tags',
            'power_state': 'Power State',
            'cpu_count': 'CPU',
            'memory_mb': 'Memory (MB)',
            'disk_total_gb': 'Disk Size (GB)',
            'os_version': 'OS Version',
            'vm_tools_version': 'VM Tools Version',
        }
        
        # Default columns if not specified
        if columns is None:
            columns = ['name', 'ip_address', 'power_state', 'cpu_count', 'memory_mb', 'os_version']
        
        data = []
        for vm in vms:
            row = {}
            for col in columns:
                if col == 'name':
                    row[column_map[col]] = vm.name
                elif col == 'vcenter_name':
                    vcenter_name = ""
                    if vm.vcenter:
                        vcenter_name = vm.vcenter.environment_name or vm.vcenter.hostname or ""
                    row[column_map[col]] = vcenter_name
                elif col == 'ip_address':
                    row[column_map[col]] = vm.get_ip_address or ""
                elif col == 'tags':
                    # Tags formatı: [{"key": "", "value": "ACompany"}, ...]
                    # Sadece value'ları virgülle ayırarak göster
                    if vm.tags and len(vm.tags) > 0:
                        tag_values = []
                        for tag in vm.tags:
                            if isinstance(tag, str):
                                tag_values.append(tag)
                            elif isinstance(tag, dict):
                                tag_value = tag.get('value') or tag.get('tag_name') or tag.get('name') or ''
                                if tag_value:
                                    tag_values.append(tag_value)
                        row[column_map[col]] = ', '.join(tag_values)
                    else:
                        row[column_map[col]] = ""
                elif col == 'power_state':
                    row[column_map[col]] = vm.power_state.value
                elif col == 'cpu_count':
                    row[column_map[col]] = vm.cpu_count
                elif col == 'memory_mb':
                    row[column_map[col]] = vm.memory_mb
                elif col == 'disk_total_gb':
                    disk_total_gb = (vm.vm_metadata or {}).get("disk_total_gb") if vm.vm_metadata else None
                    row[column_map[col]] = disk_total_gb if disk_total_gb is not None else ""
                elif col == 'os_version':
                    row[column_map[col]] = vm.os_version or ""
                elif col == 'vm_tools_version':
                    vm_tools_version = (vm.vm_metadata or {}).get("vm_tools_version") if vm.vm_metadata else None
                    row[column_map[col]] = vm_tools_version if vm_tools_version else "None"
            data.append(row)
        
        df = pd.DataFrame(data)
        output = BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='VMs')
        output.seek(0)
        return output
    
    def export_to_pdf(self, vms: List[VM], columns: Optional[List[str]] = None) -> BytesIO:
        """PDF export with optional column selection"""
        column_map = {
            'name': 'Name',
            'vcenter_name': 'vCenter',
            'ip_address': 'IP Address',
            'tags': 'Tags',
            'power_state': 'Power State',
            'cpu_count': 'CPU',
            'memory_mb': 'Memory (MB)',
            'disk_total_gb': 'Disk Size (GB)',
            'os_version': 'OS Version',
            'vm_tools_version': 'VM Tools Version',
        }
        
        # Default columns if not specified
        if columns is None:
            columns = ['name', 'ip_address', 'power_state', 'cpu_count', 'memory_mb', 'os_version']
        
        output = BytesIO()
        doc = SimpleDocTemplate(output, pagesize=letter)
        elements = []
        
        styles = getSampleStyleSheet()
        title = Paragraph("VM Inventory Report", styles['Title'])
        elements.append(title)
        elements.append(Spacer(1, 12))
        
        # Table headers - use Paragraph for consistency
        header_style = styles['Normal']
        header_style.fontSize = 10
        header_style.fontName = 'Helvetica-Bold'
        headers = [Paragraph(column_map[col].replace('&', '&amp;'), header_style) for col in columns]
        data = [headers]
        
        # Table data - wrap long text in Paragraphs for better handling
        normal_style = styles['Normal']
        normal_style.fontSize = 8
        normal_style.leading = 10
        
        for vm in vms:
            row = []
            for col in columns:
                cell_value = ""
                if col == 'name':
                    cell_value = vm.name or ""
                elif col == 'vcenter_name':
                    if vm.vcenter:
                        cell_value = vm.vcenter.environment_name or vm.vcenter.hostname or ""
                elif col == 'ip_address':
                    cell_value = vm.get_ip_address or ""
                elif col == 'tags':
                    # Tags formatı: [{"key": "", "value": "ACompany"}, ...]
                    # Sadece value'ları virgülle ayırarak göster
                    if vm.tags and len(vm.tags) > 0:
                        tag_values = []
                        for tag in vm.tags:
                            if isinstance(tag, str):
                                tag_values.append(tag)
                            elif isinstance(tag, dict):
                                tag_value = tag.get('value') or tag.get('tag_name') or tag.get('name') or ''
                                if tag_value:
                                    tag_values.append(tag_value)
                        cell_value = ', '.join(tag_values)
                    else:
                        cell_value = ""
                elif col == 'power_state':
                    cell_value = vm.power_state.value
                elif col == 'cpu_count':
                    cell_value = str(vm.cpu_count)
                elif col == 'memory_mb':
                    cell_value = str(vm.memory_mb)
                elif col == 'disk_total_gb':
                    disk_total_gb = (vm.vm_metadata or {}).get("disk_total_gb") if vm.vm_metadata else None
                    cell_value = str(disk_total_gb) if disk_total_gb is not None else ""
                elif col == 'os_version':
                    cell_value = vm.os_version or ""
                elif col == 'vm_tools_version':
                    vm_tools_version = (vm.vm_metadata or {}).get("vm_tools_version") if vm.vm_metadata else None
                    cell_value = vm_tools_version if vm_tools_version else "None"
                
                # Wrap all text in Paragraph for consistent word wrapping
                # This ensures long content wraps properly within cells
                row.append(Paragraph(str(cell_value).replace('&', '&amp;'), normal_style))
            data.append(row)
        
        # Calculate page width (letter size is 8.5 inches = 612 points)
        page_width = letter[0]
        available_width = page_width - 2 * inch  # Leave margins
        num_cols = len(columns)
        
        # Calculate column widths - distribute based on content type
        base_width = available_width / num_cols
        col_widths = []
        for col in columns:
            # Adjust width based on column type and expected content length
            if col == 'name':
                col_widths.append(base_width * 1.4)  # Name is usually longer
            elif col == 'ip_address':
                col_widths.append(base_width * 1.2)  # IP addresses can be long
            elif col == 'tags':
                col_widths.append(base_width * 1.3)  # Tags can be multiple values
            elif col == 'os_version' or col == 'vm_tools_version':
                col_widths.append(base_width * 1.5)  # Version strings can be very long
            elif col == 'vcenter_name':
                col_widths.append(base_width * 1.3)
            elif col == 'power_state':
                col_widths.append(base_width * 0.8)  # Short values
            elif col == 'cpu_count':
                col_widths.append(base_width * 0.7)  # Very short
            elif col == 'memory_mb':
                col_widths.append(base_width * 0.9)  # Medium
            elif col == 'disk_total_gb':
                col_widths.append(base_width * 1.0)  # Medium
            else:
                col_widths.append(base_width * 1.0)  # Default
        
        # Normalize widths to fit available space
        total_width = sum(col_widths)
        if total_width > 0:
            col_widths = [w * (available_width / total_width) for w in col_widths]
        
        table = Table(data, colWidths=col_widths, repeatRows=1)
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),  # Left align for better readability
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 10),  # Header font size
            ('FONTSIZE', (0, 1), (-1, -1), 8),  # Data font size
            ('BOTTOMPADDING', (0, 0), (-1, 0), 6),
            ('TOPPADDING', (0, 0), (-1, 0), 6),
            ('BOTTOMPADDING', (0, 1), (-1, -1), 3),
            ('TOPPADDING', (0, 1), (-1, -1), 3),
            ('LEFTPADDING', (0, 0), (-1, -1), 3),
            ('RIGHTPADDING', (0, 0), (-1, -1), 3),
            ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),  # Top align for better wrapping
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.beige]),  # Alternating row colors
        ]))
        
        elements.append(table)
        doc.build(elements)
        output.seek(0)
        return output
    
    def export_to_word(self, vms: List[VM], columns: Optional[List[str]] = None) -> BytesIO:
        """Word export with optional column selection"""
        column_map = {
            'name': 'Name',
            'vcenter_name': 'vCenter',
            'ip_address': 'IP Address',
            'tags': 'Tags',
            'power_state': 'Power State',
            'cpu_count': 'CPU',
            'memory_mb': 'Memory (MB)',
            'disk_total_gb': 'Disk Size (GB)',
            'os_version': 'OS Version',
            'vm_tools_version': 'VM Tools Version',
        }
        
        # Default columns if not specified
        if columns is None:
            columns = ['name', 'ip_address', 'power_state', 'cpu_count', 'memory_mb', 'os_version']
        
        doc = Document()
        doc.add_heading('VM Inventory Report', 0)
        
        # Table
        table = doc.add_table(rows=1, cols=len(columns))
        table.style = 'Light Grid Accent 1'
        
        # Header
        header_cells = table.rows[0].cells
        for i, col in enumerate(columns):
            header_cells[i].text = column_map[col]
        
        # Data rows
        for vm in vms:
            row_cells = table.add_row().cells
            for i, col in enumerate(columns):
                if col == 'name':
                    row_cells[i].text = vm.name
                elif col == 'vcenter_name':
                    vcenter_name = ""
                    if vm.vcenter:
                        vcenter_name = vm.vcenter.environment_name or vm.vcenter.hostname or ""
                    row_cells[i].text = vcenter_name
                elif col == 'ip_address':
                    row_cells[i].text = vm.ip_address or ""
                elif col == 'tags':
                    # Tags formatı: [{"key": "", "value": "ACompany"}, ...]
                    # Sadece value'ları virgülle ayırarak göster
                    if vm.tags and len(vm.tags) > 0:
                        tag_values = []
                        for tag in vm.tags:
                            if isinstance(tag, str):
                                tag_values.append(tag)
                            elif isinstance(tag, dict):
                                tag_value = tag.get('value') or tag.get('tag_name') or tag.get('name') or ''
                                if tag_value:
                                    tag_values.append(tag_value)
                        row_cells[i].text = ', '.join(tag_values)
                    else:
                        row_cells[i].text = ""
                elif col == 'power_state':
                    row_cells[i].text = vm.power_state.value
                elif col == 'cpu_count':
                    row_cells[i].text = str(vm.cpu_count)
                elif col == 'memory_mb':
                    row_cells[i].text = str(vm.memory_mb)
                elif col == 'disk_total_gb':
                    disk_total_gb = (vm.vm_metadata or {}).get("disk_total_gb") if vm.vm_metadata else None
                    row_cells[i].text = str(disk_total_gb) if disk_total_gb is not None else ""
                elif col == 'os_version':
                    row_cells[i].text = vm.os_version or ""
                elif col == 'vm_tools_version':
                    vm_tools_version = (vm.vm_metadata or {}).get("vm_tools_version") if vm.vm_metadata else None
                    row_cells[i].text = vm_tools_version if vm_tools_version else "None"
        
        output = BytesIO()
        doc.save(output)
        output.seek(0)
        return output
    
    def export_audit_logs_to_csv(self, logs: List[dict]) -> BytesIO:
        """Audit logs CSV export"""
        data = []
        for log in logs:
            data.append({
                "ID": log.get('id', ''),
                "Username": log.get('username', ''),
                "Action": log.get('action', ''),
                "Resource Type": log.get('resource_type', ''),
                "Resource ID": log.get('resource_id', ''),
                "Details": str(log.get('details', {})),
                "Timestamp": log.get('timestamp', ''),
            })
        
        df = pd.DataFrame(data)
        output = BytesIO()
        df.to_csv(output, index=False, encoding='utf-8')
        output.seek(0)
        return output
    
    def export_audit_logs_to_excel(self, logs: List[dict]) -> BytesIO:
        """Audit logs Excel export"""
        data = []
        for log in logs:
            data.append({
                "ID": log.get('id', ''),
                "Username": log.get('username', ''),
                "Action": log.get('action', ''),
                "Resource Type": log.get('resource_type', ''),
                "Resource ID": log.get('resource_id', ''),
                "Details": str(log.get('details', {})),
                "Timestamp": log.get('timestamp', ''),
            })
        
        df = pd.DataFrame(data)
        output = BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='Audit Logs')
        output.seek(0)
        return output
    
    def export_audit_logs_to_pdf(self, logs: List[dict]) -> BytesIO:
        """Audit logs PDF export"""
        output = BytesIO()
        doc = SimpleDocTemplate(output, pagesize=letter)
        elements = []
        
        styles = getSampleStyleSheet()
        title = Paragraph("Audit Logs Report", styles['Title'])
        elements.append(title)
        elements.append(Spacer(1, 12))
        
        # Table data
        data = [["ID", "Username", "Action", "Resource Type", "Resource ID", "Timestamp"]]
        for log in logs:
            data.append([
                str(log.get('id', '')),
                log.get('username', ''),
                log.get('action', ''),
                log.get('resource_type', ''),
                log.get('resource_id', '') or '',
                str(log.get('timestamp', '')),
            ])
        
        table = Table(data)
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 14),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
            ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
            ('GRID', (0, 0), (-1, -1), 1, colors.black),
        ]))
        
        elements.append(table)
        doc.build(elements)
        output.seek(0)
        return output
    
    def export_audit_logs_to_word(self, logs: List[dict]) -> BytesIO:
        """Audit logs Word export"""
        doc = Document()
        doc.add_heading('Audit Logs Report', 0)
        
        # Table
        table = doc.add_table(rows=1, cols=6)
        table.style = 'Light Grid Accent 1'
        
        # Header
        header_cells = table.rows[0].cells
        header_cells[0].text = 'ID'
        header_cells[1].text = 'Username'
        header_cells[2].text = 'Action'
        header_cells[3].text = 'Resource Type'
        header_cells[4].text = 'Resource ID'
        header_cells[5].text = 'Timestamp'
        
        # Data rows
        for log in logs:
            row_cells = table.add_row().cells
            row_cells[0].text = str(log.get('id', ''))
            row_cells[1].text = log.get('username', '')
            row_cells[2].text = log.get('action', '')
            row_cells[3].text = log.get('resource_type', '')
            row_cells[4].text = log.get('resource_id', '') or ''
            row_cells[5].text = str(log.get('timestamp', ''))
        
        output = BytesIO()
        doc.save(output)
        output.seek(0)
        return output










