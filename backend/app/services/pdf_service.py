"""
PDF Service
Generates PDF documentation for SSO and MFA setup using WeasyPrint
"""
import io
import os
import re
from datetime import datetime
from typing import Optional, List, Tuple

from app.core.logging import get_logger

logger = get_logger(__name__)

# Try to import weasyprint, but don't fail if not available
try:
    from weasyprint import HTML, CSS
    WEASYPRINT_AVAILABLE = True
except ImportError:
    WEASYPRINT_AVAILABLE = False
    logger.warning("weasyprint not installed, PDF generation will not be available")


class PDFService:
    """Service for generating PDF documentation"""
    
    def __init__(self):
        self.template_dir = os.path.join(os.path.dirname(__file__), "..", "templates", "pdf")
    
    def is_available(self) -> bool:
        """Check if PDF generation is available"""
        return WEASYPRINT_AVAILABLE
    
    def generate_sso_documentation(self, language: str = "tr") -> bytes:
        """
        Generate SSO setup documentation PDF
        
        Args:
            language: 'tr' for Turkish, 'en' for English
        
        Returns:
            PDF file as bytes
        """
        if not WEASYPRINT_AVAILABLE:
            raise RuntimeError("WeasyPrint is not installed")
        
        content = self._get_sso_content(language)
        html_content = self._wrap_html(content, self._get_sso_title(language))
        
        return self._generate_pdf(html_content)
    
    def generate_mfa_documentation(self, language: str = "tr") -> bytes:
        """
        Generate MFA setup documentation PDF
        
        Args:
            language: 'tr' for Turkish, 'en' for English
        
        Returns:
            PDF file as bytes
        """
        if not WEASYPRINT_AVAILABLE:
            raise RuntimeError("WeasyPrint is not installed")
        
        content = self._get_mfa_content(language)
        html_content = self._wrap_html(content, self._get_mfa_title(language))
        
        return self._generate_pdf(html_content)
    
    def generate_sso_admin_documentation(self, language: str = "tr") -> bytes:
        """
        Generate SSO admin setup documentation PDF
        
        Args:
            language: 'tr' for Turkish, 'en' for English
        
        Returns:
            PDF file as bytes
        """
        if not WEASYPRINT_AVAILABLE:
            raise RuntimeError("WeasyPrint is not installed")
        
        content = self._get_sso_admin_content(language)
        html_content = self._wrap_html(content, self._get_sso_admin_title(language))
        
        return self._generate_pdf(html_content)
    
    def generate_general_setup_guide(self, language: str = "tr") -> bytes:
        """
        Generate general setup guide PDF
        
        Args:
            language: 'tr' for Turkish, 'en' for English
        
        Returns:
            PDF file as bytes
        """
        if not WEASYPRINT_AVAILABLE:
            raise RuntimeError("WeasyPrint is not installed")
        
        content = self._get_general_setup_content(language)
        # Generate table of contents from content
        toc = self._generate_table_of_contents(content, language)
        # Prepend TOC to content
        content_with_toc = toc + content
        html_content = self._wrap_html(content_with_toc, self._get_general_setup_title(language))
        
        return self._generate_pdf(html_content)
    
    def _generate_pdf(self, html_content: str) -> bytes:
        """Generate PDF from HTML content"""
        try:
            html = HTML(string=html_content)
            css = CSS(string=self._get_css())
            
            pdf_buffer = io.BytesIO()
            html.write_pdf(pdf_buffer, stylesheets=[css])
            pdf_buffer.seek(0)
            
            return pdf_buffer.getvalue()
        except Exception as e:
            logger.error(f"PDF generation error: {e}", exc_info=True)
            raise
    
    def _wrap_html(self, content: str, title: str) -> str:
        """Wrap content in HTML document structure"""
        return f"""
<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <title>{title}</title>
</head>
<body>
    <div class="header">
        <h1>{title}</h1>
        <p class="date">DttAdvance Enterprise Platform - {datetime.now().strftime('%Y-%m-%d')}</p>
    </div>
    <div class="content">
        {content}
    </div>
    <div class="footer">
        <p>DttAdvance Enterprise Platform &copy; {datetime.now().year}</p>
    </div>
</body>
</html>
"""
    
    def _get_css(self) -> str:
        """Get CSS styles for PDF"""
        return """
@page {
    size: A4;
    margin: 2cm;
}

body {
    font-family: 'DejaVu Sans', 'Noto Sans', Arial, sans-serif;
    font-size: 11pt;
    line-height: 1.6;
    color: #333;
}

.header {
    border-bottom: 2px solid #2196F3;
    padding-bottom: 20px;
    margin-bottom: 30px;
}

.header h1 {
    color: #1976D2;
    margin: 0;
    font-size: 24pt;
}

.header .date {
    color: #666;
    margin-top: 5px;
    font-size: 10pt;
}

.content h2 {
    color: #1976D2;
    border-bottom: 1px solid #BBDEFB;
    padding-bottom: 8px;
    margin-top: 25px;
}

.content h3 {
    color: #1565C0;
    margin-top: 20px;
}

.content ul, .content ol {
    margin-left: 20px;
}

.content li {
    margin-bottom: 8px;
}

.content code {
    background-color: #f5f5f5;
    padding: 2px 6px;
    border-radius: 3px;
    font-family: 'DejaVu Sans Mono', monospace;
    font-size: 10pt;
}

.content pre {
    background-color: #263238;
    color: #ECEFF1;
    padding: 15px;
    border-radius: 5px;
    overflow-x: auto;
    font-family: 'DejaVu Sans Mono', monospace;
    font-size: 9pt;
}

.content .note {
    background-color: #E3F2FD;
    border-left: 4px solid #2196F3;
    padding: 15px;
    margin: 15px 0;
}

.content .warning {
    background-color: #FFF3E0;
    border-left: 4px solid #FF9800;
    padding: 15px;
    margin: 15px 0;
}

.content .important {
    background-color: #FFEBEE;
    border-left: 4px solid #F44336;
    padding: 15px;
    margin: 15px 0;
}

.content table {
    width: 100%;
    border-collapse: collapse;
    margin: 15px 0;
}

.content th, .content td {
    border: 1px solid #ddd;
    padding: 10px;
    text-align: left;
}

.content th {
    background-color: #E3F2FD;
    font-weight: bold;
}

.footer {
    position: fixed;
    bottom: 0;
    left: 0;
    right: 0;
    text-align: center;
    font-size: 9pt;
    color: #999;
    border-top: 1px solid #ddd;
    padding-top: 10px;
}
"""
    
    def _get_sso_title(self, language: str) -> str:
        """Get SSO documentation title"""
        if language == "en":
            return "Single Sign-On (SSO) Setup Guide"
        return "Tek Oturum Açma (SSO) Kurulum Rehberi"
    
    def _get_sso_admin_title(self, language: str) -> str:
        """Get SSO admin documentation title"""
        if language == "en":
            return "Single Sign-On (SSO) Administrator Setup Guide"
        return "Tek Oturum Açma (SSO) Yönetici Kurulum Rehberi"
    
    def _get_mfa_title(self, language: str) -> str:
        """Get MFA documentation title"""
        if language == "en":
            return "Multi-Factor Authentication (MFA) Setup Guide"
        return "Çok Faktörlü Kimlik Doğrulama (MFA) Kurulum Rehberi"
    
    def _get_general_setup_title(self, language: str) -> str:
        """Get general setup guide title"""
        if language == "en":
            return "General Setup and User Guide"
        return "Genel Kurulum ve Kullanım Rehberi"
    
    def _generate_table_of_contents(self, content: str, language: str) -> str:
        """
        Generate table of contents from HTML content by parsing headings
        
        Args:
            content: HTML content with headings
            language: 'tr' for Turkish, 'en' for English
        
        Returns:
            HTML table of contents
        """
        # Extract headings with their levels, numbers and text
        headings: List[Tuple[int, str, str]] = []
        
        # Pattern to match h2, h3, h4 tags and extract number and text
        # Matches: <h2>1. Title</h2>, <h3>1.1 Subtitle</h3>, <h4>1.1.1 Sub-subtitle</h4>
        pattern = r'<h([2-4])>(\d+(?:\.\d+)*)\.\s*(.+?)</h[2-4]>'
        
        for match in re.finditer(pattern, content):
            level = int(match.group(1))  # 2, 3, or 4
            number = match.group(2)  # e.g., "1", "1.1", "1.1.1"
            text = match.group(3).strip()  # Title text
            
            headings.append((level, number, text))
        
        if not headings:
            return ""
        
        # Generate TOC HTML
        toc_title = "İçindekiler" if language == "tr" else "Table of Contents"
        toc_html = f'<h2>{toc_title}</h2>\n<ol>\n'
        
        for level, number, text in headings:
            # Format: 1. Title, 1.1 Subtitle, 1.1.1 Sub-subtitle
            toc_html += f'<li><strong>{number}. {text}</strong></li>\n'
        
        toc_html += '</ol>\n'
        
        return toc_html
    
    def _get_sso_content(self, language: str) -> str:
        """Get SSO documentation content"""
        if language == "en":
            return self._get_sso_content_en()
        return self._get_sso_content_tr()
    
    def _get_mfa_content(self, language: str) -> str:
        """Get MFA documentation content"""
        if language == "en":
            return self._get_mfa_content_en()
        return self._get_mfa_content_tr()
    
    def _get_sso_admin_content(self, language: str) -> str:
        """Get SSO admin documentation content"""
        if language == "en":
            return self._get_sso_admin_content_en()
        return self._get_sso_admin_content_tr()
    
    def _get_general_setup_content(self, language: str) -> str:
        """Get general setup guide content"""
        if language == "en":
            return self._get_general_setup_content_en()
        return self._get_general_setup_content_tr()
    
    def _get_sso_content_tr(self) -> str:
        """Turkish SSO documentation"""
        return """
<h2>1. Genel Bakış</h2>
<p>
    Single Sign-On (SSO), Active Directory domain'ine bağlı Windows bilgisayarlardan 
    DataCop uygulamasına otomatik olarak giriş yapmanızı sağlar. Domain kimlik bilgileriniz 
    kullanılarak, kullanıcı adı ve şifre girmenize gerek kalmadan sisteme erişebilirsiniz.
</p>

<div class="note">
    <strong>Not:</strong> SSO özelliği sadece domain'e katılmış (domain-joined) Windows 
    bilgisayarlarda çalışır. Kişisel cihazlardan veya domain dışından erişimlerde 
    normal kullanıcı adı/şifre ile giriş yapmanız gerekir.
</div>

<h2>2. Sistem Gereksinimleri</h2>
<ul>
    <li>Windows 10/11 veya Windows Server 2016+ işletim sistemi</li>
    <li>Active Directory domain'ine katılmış bilgisayar</li>
    <li>Desteklenen tarayıcı: Microsoft Edge, Google Chrome, Mozilla Firefox</li>
    <li>Kurumsal ağa bağlantı (VPN veya ofis ağı)</li>
</ul>

<h2>3. Tarayıcı Ayarları</h2>

<h3>3.1 Microsoft Edge / Google Chrome</h3>
<p>Edge ve Chrome tarayıcılar genellikle Windows Entegre Kimlik Doğrulamasını otomatik 
olarak destekler. Ek ayar gerekmez.</p>

<p>Sorun yaşarsanız:</p>
<ol>
    <li>Windows Ayarları'nı açın</li>
    <li>Hesaplar &gt; İş veya okul erişimi'ne gidin</li>
    <li>Kurumsal hesabınızın bağlı olduğunu doğrulayın</li>
</ol>

<h3>3.2 Mozilla Firefox</h3>
<p>Firefox için aşağıdaki ayarları yapmanız gerekir:</p>
<ol>
    <li>Firefox adres çubuğuna <code>about:config</code> yazın ve Enter'a basın</li>
    <li>"Riski kabul ediyorum" butonuna tıklayın</li>
    <li>Arama kutusuna <code>network.negotiate-auth.trusted-uris</code> yazın</li>
    <li>Değeri çift tıklayarak şirket domain'inizi ekleyin (örn: <code>.sirket.com</code>)</li>
    <li><code>network.negotiate-auth.delegation-uris</code> için de aynı değeri ekleyin</li>
</ol>

<h2>4. Internet Explorer / Windows Internet Ayarları</h2>
<p>Bazı durumlarda Windows Internet ayarlarını yapılandırmanız gerekebilir:</p>
<ol>
    <li>Denetim Masası'nı açın</li>
    <li>Ağ ve Internet &gt; Internet Seçenekleri'ne gidin</li>
    <li>Güvenlik sekmesini seçin</li>
    <li>"Yerel intranet" bölgesini seçin ve "Siteler" butonuna tıklayın</li>
    <li>"Gelişmiş" butonuna tıklayın</li>
    <li>DataCop URL'sini ekleyin (örn: <code>https://datacop.sirket.com</code>)</li>
    <li>Tamam ile kaydedip çıkın</li>
</ol>

<h2>5. SSO ile Giriş</h2>
<ol>
    <li>Tarayıcınızı açın</li>
    <li>DataCop adresine gidin</li>
    <li>Sistem otomatik olarak domain kimlik bilgilerinizi algılayacaktır</li>
    <li>Rolünüze göre Admin veya Customer paneline yönlendirileceksiniz</li>
</ol>

<div class="warning">
    <strong>Uyarı:</strong> Customer rolündeki kullanıcılar için SSO ile giriş sonrası 
    ek olarak MFA (Çok Faktörlü Kimlik Doğrulama) gerekecektir.
</div>

<h2>6. Sorun Giderme</h2>

<h3>6.1 SSO Çalışmıyor</h3>
<table>
    <tr>
        <th>Sorun</th>
        <th>Çözüm</th>
    </tr>
    <tr>
        <td>Kullanıcı adı/şifre formu gösteriliyor</td>
        <td>Bilgisayarınızın domain'e bağlı olduğundan emin olun. <code>whoami</code> 
        komutuyla kontrol edebilirsiniz.</td>
    </tr>
    <tr>
        <td>"Kimlik doğrulama başarısız" hatası</td>
        <td>IT ekibinizle iletişime geçin. Hesabınızın aktif olduğundan emin olun.</td>
    </tr>
    <tr>
        <td>Tarayıcı sürekli kimlik soruyor</td>
        <td>Yukarıdaki tarayıcı ayarlarını kontrol edin ve "Güvenilir Siteler" ayarını yapın.</td>
    </tr>
</table>

<h3>6.2 Destek</h3>
<p>Sorun devam ederse IT Destek ekibinize başvurun:</p>
<ul>
    <li>Kullandığınız tarayıcı ve sürümü</li>
    <li>Bilgisayar adı</li>
    <li>Aldığınız hata mesajının ekran görüntüsü</li>
</ul>
"""
    
    def _get_sso_content_en(self) -> str:
        """English SSO documentation"""
        return """
<h2>1. Overview</h2>
<p>
    Single Sign-On (SSO) allows you to automatically log in to the DataCop application 
    from Windows computers joined to the Active Directory domain. Using your domain credentials, 
    you can access the system without entering a username and password.
</p>

<div class="note">
    <strong>Note:</strong> The SSO feature only works on domain-joined Windows computers. 
    For access from personal devices or outside the domain, you will need to log in with 
    a username and password.
</div>

<h2>2. System Requirements</h2>
<ul>
    <li>Windows 10/11 or Windows Server 2016+ operating system</li>
    <li>Computer joined to the Active Directory domain</li>
    <li>Supported browser: Microsoft Edge, Google Chrome, Mozilla Firefox</li>
    <li>Corporate network connection (VPN or office network)</li>
</ul>

<h2>3. Browser Settings</h2>

<h3>3.1 Microsoft Edge / Google Chrome</h3>
<p>Edge and Chrome browsers typically support Windows Integrated Authentication 
automatically. No additional settings are required.</p>

<p>If you experience issues:</p>
<ol>
    <li>Open Windows Settings</li>
    <li>Go to Accounts &gt; Access work or school</li>
    <li>Verify that your corporate account is connected</li>
</ol>

<h3>3.2 Mozilla Firefox</h3>
<p>For Firefox, you need to configure the following settings:</p>
<ol>
    <li>Type <code>about:config</code> in the Firefox address bar and press Enter</li>
    <li>Click "Accept the Risk and Continue"</li>
    <li>Search for <code>network.negotiate-auth.trusted-uris</code></li>
    <li>Double-click to add your company domain (e.g., <code>.company.com</code>)</li>
    <li>Add the same value for <code>network.negotiate-auth.delegation-uris</code></li>
</ol>

<h2>4. Internet Explorer / Windows Internet Settings</h2>
<p>In some cases, you may need to configure Windows Internet settings:</p>
<ol>
    <li>Open Control Panel</li>
    <li>Go to Network and Internet &gt; Internet Options</li>
    <li>Select the Security tab</li>
    <li>Select "Local intranet" zone and click "Sites"</li>
    <li>Click "Advanced"</li>
    <li>Add the DataCop URL (e.g., <code>https://datacop.company.com</code>)</li>
    <li>Click OK to save and exit</li>
</ol>

<h2>5. Logging in with SSO</h2>
<ol>
    <li>Open your browser</li>
    <li>Navigate to the DataCop address</li>
    <li>The system will automatically detect your domain credentials</li>
    <li>You will be redirected to the Admin or Customer panel based on your role</li>
</ol>

<div class="warning">
    <strong>Warning:</strong> Users with the Customer role will require additional 
    MFA (Multi-Factor Authentication) after SSO login.
</div>

<h2>6. Troubleshooting</h2>

<h3>6.1 SSO Not Working</h3>
<table>
    <tr>
        <th>Issue</th>
        <th>Solution</th>
    </tr>
    <tr>
        <td>Username/password form is displayed</td>
        <td>Make sure your computer is joined to the domain. You can check with 
        the <code>whoami</code> command.</td>
    </tr>
    <tr>
        <td>"Authentication failed" error</td>
        <td>Contact your IT team. Make sure your account is active.</td>
    </tr>
    <tr>
        <td>Browser keeps asking for credentials</td>
        <td>Check the browser settings above and configure "Trusted Sites".</td>
    </tr>
</table>

<h3>6.2 Support</h3>
<p>If the issue persists, contact your IT Support team with:</p>
<ul>
    <li>Browser and version you are using</li>
    <li>Computer name</li>
    <li>Screenshot of the error message</li>
</ul>
"""
    
    def _get_mfa_content_tr(self) -> str:
        """Turkish MFA documentation"""
        return """
<h2>1. Genel Bakış</h2>
<p>
    Çok Faktörlü Kimlik Doğrulama (MFA), hesabınıza ek bir güvenlik katmanı ekler. 
    Şifrenizin yanı sıra, telefonunuzdaki bir uygulama tarafından oluşturulan 
    6 haneli bir kod ile giriş yapmanız gerekir.
</p>

<div class="important">
    <strong>Önemli:</strong> MFA ayarlandıktan sonra, her giriş için telefonunuzdaki 
    authenticator uygulamasına ihtiyacınız olacaktır. Uygulamayı silmeyin veya 
    yedek kodlarınızı kaybetmeyin!
</div>

<h2>2. Desteklenen Authenticator Uygulamaları</h2>
<p>Aşağıdaki uygulamalardan herhangi birini kullanabilirsiniz:</p>
<ul>
    <li><strong>Google Authenticator</strong> - Android ve iOS</li>
    <li><strong>Microsoft Authenticator</strong> - Android ve iOS</li>
    <li><strong>Authy</strong> - Android, iOS ve Masaüstü</li>
    <li><strong>1Password</strong> - Tüm platformlar (şifre yöneticisi)</li>
    <li><strong>Bitwarden</strong> - Tüm platformlar (şifre yöneticisi)</li>
</ul>

<h2>3. Uygulama Kurulumu</h2>

<h3>3.1 Google Authenticator</h3>
<ol>
    <li><strong>Android:</strong> Google Play Store'dan "Google Authenticator" arayın ve yükleyin</li>
    <li><strong>iOS:</strong> App Store'dan "Google Authenticator" arayın ve yükleyin</li>
    <li>Uygulamayı açın ve "Başla" butonuna tıklayın</li>
</ol>

<h3>3.2 Microsoft Authenticator</h3>
<ol>
    <li><strong>Android:</strong> Google Play Store'dan "Microsoft Authenticator" arayın ve yükleyin</li>
    <li><strong>iOS:</strong> App Store'dan "Microsoft Authenticator" arayın ve yükleyin</li>
    <li>Uygulamayı açın ve hesap ekleme adımlarını takip edin</li>
</ol>

<h2>4. DataCop MFA Kurulumu</h2>

<h3>Adım 1: Giriş Yapın</h3>
<ol>
    <li>DataCop uygulamasına kullanıcı adı ve şifrenizle giriş yapın</li>
    <li>İlk girişinizde MFA kurulum ekranı otomatik olarak açılacaktır</li>
</ol>

<h3>Adım 2: QR Kodu Okutun</h3>
<ol>
    <li>Ekranda görünen QR kodunu telefonunuzla okutun</li>
    <li>Authenticator uygulamanızda "+" veya "Hesap Ekle" butonuna tıklayın</li>
    <li>"QR Kodu Tara" seçeneğini seçin</li>
    <li>Kameranızı QR koda tutun</li>
</ol>

<div class="note">
    <strong>Not:</strong> QR kodu taramak için kamera izni vermeniz gerekebilir. 
    Ayrıca ekranınızın yeterince aydınlık olduğundan emin olun.
</div>

<h3>Adım 3: Manuel Giriş (Opsiyonel)</h3>
<p>QR kodu okutamıyorsanız, "Kodu manuel girin" seçeneğini kullanabilirsiniz:</p>
<ol>
    <li>"Manuel giriş" veya "Enter a setup key" seçeneğini seçin</li>
    <li>Hesap adı olarak e-posta adresinizi girin</li>
    <li>Ekranda gösterilen gizli anahtarı girin</li>
    <li>"Zamana dayalı" (Time-based) seçeneğini seçin</li>
</ol>

<h3>Adım 4: Kodu Doğrulayın</h3>
<ol>
    <li>Authenticator uygulamanızda görünen 6 haneli kodu girin</li>
    <li>"Doğrula" butonuna tıklayın</li>
    <li>Kod doğrulandıktan sonra MFA aktif olacaktır</li>
</ol>

<h3>Adım 5: Yedek Kodları Kaydedin</h3>
<ol>
    <li>Size 10 adet tek kullanımlık yedek kod verilecektir</li>
    <li>Bu kodları güvenli bir yere yazın veya yazdırın</li>
    <li>Her kod sadece bir kez kullanılabilir</li>
</ol>

<div class="important">
    <strong>Önemli:</strong> Yedek kodlarınızı güvenli bir yerde saklayın! 
    Telefonunuzu kaybederseniz veya authenticator uygulamasını silerseniz, 
    bu kodlar tek giriş yolunuz olacaktır.
</div>

<h2>5. MFA ile Giriş</h2>
<ol>
    <li>Kullanıcı adı ve şifrenizi girin</li>
    <li>Authenticator uygulamanızı açın</li>
    <li>DataCop hesabı için gösterilen 6 haneli kodu girin</li>
    <li>"Bu cihazı hatırla" seçeneğini işaretleyebilirsiniz (opsiyonel)</li>
    <li>"Giriş" butonuna tıklayın</li>
</ol>

<div class="note">
    <strong>Cihazı Hatırla:</strong> Bu seçeneği işaretlerseniz, belirlenen süre 
    boyunca aynı cihazda tekrar MFA kodu girmeniz gerekmez. Güvenilir 
    cihazlarda bu özelliği kullanabilirsiniz.
</div>

<h2>6. Yedek Kod ile Giriş</h2>
<p>Telefonunuza erişemiyorsanız yedek kod kullanabilirsiniz:</p>
<ol>
    <li>MFA kod giriş ekranında "Yedek kod kullan" linkine tıklayın</li>
    <li>Kaydettiğiniz yedek kodlardan birini girin (örn: ABCD-EFGH)</li>
    <li>Her yedek kod sadece bir kez kullanılabilir</li>
</ol>

<h2>7. Sorun Giderme</h2>

<h3>7.1 Kod Kabul Edilmiyor</h3>
<table>
    <tr>
        <th>Sorun</th>
        <th>Çözüm</th>
    </tr>
    <tr>
        <td>Kod her zaman yanlış</td>
        <td>Telefonunuzun saatinin doğru olduğundan emin olun. Ayarlar > Tarih ve Saat > 
        "Otomatik olarak ayarla" seçeneğini etkinleştirin.</td>
    </tr>
    <tr>
        <td>Kod süresi doluyor</td>
        <td>Kodlar 30 saniye geçerlidir. Yeni bir kod bekleyin ve hızlıca girin.</td>
    </tr>
    <tr>
        <td>Yanlış hesap</td>
        <td>Authenticator'da birden fazla hesap varsa, DataCop hesabını seçtiğinizden emin olun.</td>
    </tr>
</table>

<h3>7.2 Telefon Kayboldu/Değişti</h3>
<ol>
    <li>Yedek kodlarınızdan birini kullanarak giriş yapın</li>
    <li>IT yöneticinizden MFA'nızı sıfırlamasını isteyin</li>
    <li>Yeni telefonunuzda MFA'yı tekrar kurun</li>
</ol>

<h3>7.3 Authenticator Uygulaması Silindi</h3>
<ol>
    <li>Yedek kodlarınızdan birini kullanarak giriş yapın</li>
    <li>IT yöneticinizden MFA'nızı sıfırlamasını isteyin</li>
    <li>Uygulamayı yeniden yükleyin ve MFA'yı tekrar kurun</li>
</ol>

<h2>8. Güvenlik Önerileri</h2>
<ul>
    <li>Yedek kodlarınızı dijital ortamda (şifre yöneticisi) veya fiziksel olarak güvenli bir yerde saklayın</li>
    <li>Yedek kodları ekran görüntüsü olarak telefonunuzda saklamayın</li>
    <li>QR kodunun fotoğrafını çekmeyin veya paylaşmayın</li>
    <li>Authenticator uygulamanızı şifre veya biyometrik ile koruyun</li>
    <li>Güvenilir olmayan cihazlarda "Cihazı hatırla" seçeneğini kullanmayın</li>
</ul>
"""
    
    def _get_mfa_content_en(self) -> str:
        """English MFA documentation"""
        return """
<h2>1. Overview</h2>
<p>
    Multi-Factor Authentication (MFA) adds an extra layer of security to your account. 
    In addition to your password, you will need to enter a 6-digit code generated 
    by an app on your phone to log in.
</p>

<div class="important">
    <strong>Important:</strong> After MFA is set up, you will need the authenticator 
    app on your phone for every login. Do not delete the app or lose your backup codes!
</div>

<h2>2. Supported Authenticator Apps</h2>
<p>You can use any of the following apps:</p>
<ul>
    <li><strong>Google Authenticator</strong> - Android and iOS</li>
    <li><strong>Microsoft Authenticator</strong> - Android and iOS</li>
    <li><strong>Authy</strong> - Android, iOS, and Desktop</li>
    <li><strong>1Password</strong> - All platforms (password manager)</li>
    <li><strong>Bitwarden</strong> - All platforms (password manager)</li>
</ul>

<h2>3. App Installation</h2>

<h3>3.1 Google Authenticator</h3>
<ol>
    <li><strong>Android:</strong> Search for "Google Authenticator" in Google Play Store and install</li>
    <li><strong>iOS:</strong> Search for "Google Authenticator" in App Store and install</li>
    <li>Open the app and tap "Get Started"</li>
</ol>

<h3>3.2 Microsoft Authenticator</h3>
<ol>
    <li><strong>Android:</strong> Search for "Microsoft Authenticator" in Google Play Store and install</li>
    <li><strong>iOS:</strong> Search for "Microsoft Authenticator" in App Store and install</li>
    <li>Open the app and follow the account setup steps</li>
</ol>

<h2>4. DataCop MFA Setup</h2>

<h3>Step 1: Log In</h3>
<ol>
    <li>Log in to DataCop with your username and password</li>
    <li>The MFA setup screen will automatically appear on your first login</li>
</ol>

<h3>Step 2: Scan QR Code</h3>
<ol>
    <li>Scan the QR code displayed on screen with your phone</li>
    <li>In your authenticator app, tap "+" or "Add Account"</li>
    <li>Select "Scan QR Code"</li>
    <li>Point your camera at the QR code</li>
</ol>

<div class="note">
    <strong>Note:</strong> You may need to grant camera permission to scan QR codes. 
    Also make sure your screen is bright enough.
</div>

<h3>Step 3: Manual Entry (Optional)</h3>
<p>If you cannot scan the QR code, you can use "Enter code manually":</p>
<ol>
    <li>Select "Manual entry" or "Enter a setup key"</li>
    <li>Enter your email address as the account name</li>
    <li>Enter the secret key shown on screen</li>
    <li>Select "Time-based" option</li>
</ol>

<h3>Step 4: Verify the Code</h3>
<ol>
    <li>Enter the 6-digit code shown in your authenticator app</li>
    <li>Click "Verify"</li>
    <li>MFA will be activated after the code is verified</li>
</ol>

<h3>Step 5: Save Backup Codes</h3>
<ol>
    <li>You will receive 10 one-time backup codes</li>
    <li>Write down or print these codes and store them securely</li>
    <li>Each code can only be used once</li>
</ol>

<div class="important">
    <strong>Important:</strong> Store your backup codes in a safe place! 
    If you lose your phone or delete the authenticator app, 
    these codes will be your only way to log in.
</div>

<h2>5. Logging in with MFA</h2>
<ol>
    <li>Enter your username and password</li>
    <li>Open your authenticator app</li>
    <li>Enter the 6-digit code shown for your DataCop account</li>
    <li>You can check "Remember this device" (optional)</li>
    <li>Click "Login"</li>
</ol>

<div class="note">
    <strong>Remember Device:</strong> If you check this option, you won't need to 
    enter an MFA code again on the same device for the configured period. 
    Use this feature on trusted devices only.
</div>

<h2>6. Logging in with Backup Code</h2>
<p>If you cannot access your phone, you can use a backup code:</p>
<ol>
    <li>Click "Use backup code" on the MFA code entry screen</li>
    <li>Enter one of your saved backup codes (e.g., ABCD-EFGH)</li>
    <li>Each backup code can only be used once</li>
</ol>

<h2>7. Troubleshooting</h2>

<h3>7.1 Code Not Accepted</h3>
<table>
    <tr>
        <th>Issue</th>
        <th>Solution</th>
    </tr>
    <tr>
        <td>Code is always wrong</td>
        <td>Make sure your phone's time is correct. Go to Settings > Date & Time > 
        enable "Set automatically".</td>
    </tr>
    <tr>
        <td>Code expires too fast</td>
        <td>Codes are valid for 30 seconds. Wait for a new code and enter it quickly.</td>
    </tr>
    <tr>
        <td>Wrong account</td>
        <td>If you have multiple accounts in Authenticator, make sure you select the DataCop account.</td>
    </tr>
</table>

<h3>7.2 Phone Lost/Changed</h3>
<ol>
    <li>Log in using one of your backup codes</li>
    <li>Ask your IT administrator to reset your MFA</li>
    <li>Set up MFA again on your new phone</li>
</ol>

<h3>7.3 Authenticator App Deleted</h3>
<ol>
    <li>Log in using one of your backup codes</li>
    <li>Ask your IT administrator to reset your MFA</li>
    <li>Reinstall the app and set up MFA again</li>
</ol>

<h2>8. Security Recommendations</h2>
<ul>
    <li>Store your backup codes digitally (in a password manager) or physically in a secure location</li>
    <li>Do not save backup codes as screenshots on your phone</li>
    <li>Do not take photos of or share the QR code</li>
    <li>Protect your authenticator app with a password or biometrics</li>
    <li>Do not use "Remember device" on untrusted devices</li>
</ul>
"""
    
    def _get_sso_admin_content_tr(self) -> str:
        """Turkish SSO admin documentation"""
        return """
<h2>1. Genel Bakış</h2>
<p>
    Bu rehber, DataCop uygulamasında Single Sign-On (SSO) özelliğini yapılandırmak için 
    gerekli adımları açıklar. SSO, Active Directory domain'ine bağlı Windows bilgisayarlardan 
    otomatik giriş yapılmasını sağlar.
</p>

<div class="important">
    <strong>Önemli:</strong> Bu işlemler Domain Administrator yetkileri gerektirir. 
    AD yöneticisi ile koordinasyon içinde çalışın.
</div>

<h2>2. Sistem Gereksinimleri</h2>
<ul>
    <li>Active Directory Domain Controller erişimi</li>
    <li>Windows Server (SPN ve keytab oluşturmak için)</li>
    <li>Linux sunucu (DataCop backend'inin çalıştığı)</li>
    <li>Kerberos client araçları (Linux'ta)</li>
    <li>Domain Administrator veya Service Account oluşturma yetkisi</li>
</ul>

<h2>3. Active Directory Yapılandırması</h2>

<h3>3.1 Service Account Oluşturma (Önerilen)</h3>
<p>SSO için özel bir service account oluşturmanız önerilir:</p>
<ol>
    <li>Active Directory Users and Computers'ı açın</li>
    <li>Yeni bir kullanıcı oluşturun (örn: <code>svc-datacop</code>)</li>
    <li>Aşağıdaki özellikleri ayarlayın:
        <ul>
            <li><strong>User cannot change password</strong> - İşaretli</li>
            <li><strong>Password never expires</strong> - İşaretli</li>
            <li><strong>Account is trusted for delegation</strong> - İşaretli (opsiyonel)</li>
        </ul>
    </li>
    <li>Güçlü bir şifre belirleyin ve kaydedin</li>
</ol>

<div class="note">
    <strong>Not:</strong> Service account şifresini güvenli bir yerde saklayın. 
    Keytab oluştururken bu şifreye ihtiyacınız olacak.
</div>

<h3>3.2 Service Principal Name (SPN) Oluşturma</h3>
<p>SPN, Kerberos kimlik doğrulaması için gereklidir. Format: <code>HTTP/hostname.domain.com</code></p>

<h4>Yöntem 1: setspn Komutu ile (PowerShell veya CMD)</h4>
<pre>
# Service account için SPN oluştur
setspn -A HTTP/appname.domain.com DOMAIN\\svc-datacop

# SPN'in oluşturulduğunu doğrula
setspn -L DOMAIN\\svc-datacop
</pre>

<h4>Yöntem 2: ADSI Edit ile</h4>
<ol>
    <li>ADSI Edit'i açın</li>
    <li>Service account'u bulun</li>
    <li>Sağ tıklayın → Properties</li>
    <li><code>servicePrincipalName</code> özelliğini düzenleyin</li>
    <li><code>HTTP/appname.domain.com</code> ekleyin</li>
</ol>

<div class="warning">
    <strong>Uyarı:</strong> SPN formatı çok önemlidir. Hostname ve domain adı tam olarak 
    eşleşmelidir. Örnek: <code>HTTP/appname.domain.local</code>
</div>

<h3>3.3 Keytab Dosyası Oluşturma</h3>
<p>Keytab dosyası, Linux sunucuda Kerberos kimlik doğrulaması için kullanılır.</p>

<h4>Windows Server'da ktpass Kullanarak</h4>
<ol>
    <li>Windows Server'da <strong>Remote Server Administration Tools (RSAT)</strong> yüklü olmalı</li>
    <li>Command Prompt'u <strong>Administrator</strong> olarak açın</li>
    <li>Aşağıdaki komutu çalıştırın:
<pre>
ktpass -princ HTTP/appname.domain.com@DOMAIN.COM ^
       -mapuser DOMAIN\\svc-datacop ^
       -pass PASSWORD ^
       -out C:\\temp\\http.keytab ^
       -crypto ALL ^
       -ptype KRB5_NT_PRINCIPAL
</pre>
    </li>
    <li>Komut parametreleri:
        <ul>
            <li><code>-princ</code>: Service Principal Name (büyük harfle realm)</li>
            <li><code>-mapuser</code>: Service account (DOMAIN\\username formatında)</li>
            <li><code>-pass</code>: Service account şifresi</li>
            <li><code>-out</code>: Keytab dosyasının kaydedileceği yol</li>
            <li><code>-crypto ALL</code>: Tüm şifreleme algoritmalarını destekle</li>
        </ul>
    </li>
</ol>

<h4>Alternatif: Linux'ta ktutil Kullanarak</h4>
<p>Eğer Windows Server erişiminiz yoksa, Linux'ta da keytab oluşturabilirsiniz:</p>
<ol>
    <li>Kerberos client araçlarını yükleyin: <code>yum install krb5-workstation</code></li>
    <li>Service account şifresi ile ticket alın:
<pre>
kinit svc-datacop@DOMAIN.COM
</pre>
    </li>
    <li>Keytab oluşturun:
<pre>
ktutil
addent -password -p HTTP/appname.domain.com@DOMAIN.COM -k 1 -e aes256-cts-hmac-sha1-96
addent -password -p HTTP/appname.domain.com@DOMAIN.COM -k 1 -e aes128-cts-hmac-sha1-96
wkt http.keytab
quit
</pre>
    </li>
</ol>

<div class="important">
    <strong>Güvenlik:</strong> Keytab dosyası hassas bilgiler içerir. Oluşturduktan sonra 
    güvenli bir şekilde Linux sunucuya aktarın ve Windows'taki kopyayı silin.
</div>

<h3>3.4 Group Policy Yapılandırması (Zorunlu)</h3>
<p>
    Windows 10/11 ve Windows Server 2016+ sistemlerinde, Kerberos kimlik doğrulamasının 
    çalışması için Group Policy'de <strong>Authentication Server Allowlist</strong> ayarının 
    yapılandırılması gereklidir. Bu ayar olmadan client makineler SSO ile giriş yapamaz.
</p>

<div class="warning">
    <strong>Kritik:</strong> Bu adım SSO'nun çalışması için zorunludur. Group Policy 
    yapılandırması yapılmadan SSO başarılı olmayacaktır.
</div>

<h4>Adım 1: Group Policy Management Console'u Açma</h4>
<ol>
    <li>Domain Controller veya Group Policy Management Tools yüklü bir Windows Server/Client üzerinde çalışın</li>
    <li><strong>Group Policy Management</strong> konsolunu açın:
        <ul>
            <li>Windows Server: <strong>Server Manager</strong> → <strong>Tools</strong> → <strong>Group Policy Management</strong></li>
            <li>Windows Client: RSAT yüklüyse <strong>Start</strong> → <strong>Windows Administrative Tools</strong> → <strong>Group Policy Management</strong></li>
        </ul>
    </li>
</ol>

<h4>Adım 2: Group Policy Object (GPO) Oluşturma veya Düzenleme</h4>
<ol>
    <li>Group Policy Management konsolunda domain'inizi genişletin</li>
    <li>Mevcut bir GPO'yu düzenlemek için sağ tıklayın → <strong>Edit</strong></li>
    <li>Veya yeni bir GPO oluşturmak için:
        <ul>
            <li><strong>Group Policy Objects</strong> klasörüne sağ tıklayın</li>
            <li><strong>New</strong> seçeneğini seçin</li>
            <li>GPO'ya bir isim verin (örn: <code>DataCop SSO Configuration</code>)</li>
            <li><strong>OK</strong> butonuna tıklayın</li>
        </ul>
    </li>
</ol>

<h4>Adım 3: Authentication Server Allowlist Ayarlarını Yapılandırma</h4>
<ol>
    <li>GPO Editor'da aşağıdaki yolu takip edin:
        <ul>
            <li><strong>Computer Configuration</strong> → <strong>Policies</strong> → <strong>Administrative Templates</strong> → <strong>System</strong> → <strong>Kerberos</strong></li>
        </ul>
    </li>
    <li><strong>Specify Kerberos client realm settings</strong> veya <strong>Specify authentication server allowlist</strong> ayarını bulun</li>
    <li>Eğer bu ayarlar görünmüyorsa:
        <ul>
            <li>Windows 10/11 ve Windows Server 2019+ için: <strong>System</strong> → <strong>Kerberos</strong> altında <strong>Specify authentication server allowlist</strong> ayarı mevcuttur</li>
            <li>Eski sürümler için: <strong>System</strong> → <strong>Kerberos</strong> altında <strong>Specify Kerberos client realm settings</strong> ayarını kullanın</li>
        </ul>
    </li>
    <li>İlgili ayarı çift tıklayarak açın</li>
    <li><strong>Enabled</strong> seçeneğini işaretleyin</li>
    <li><strong>Show...</strong> butonuna tıklayın</li>
</ol>

<h4>Adım 4: Domain Allowlist Değerini Ekleme</h4>
<ol>
    <li>Açılan <strong>Show Contents</strong> penceresinde:</li>
    <li><strong>Add...</strong> butonuna tıklayın</li>
    <li><strong>Value name</strong> alanına domain'inizi wildcard formatında girin:
        <ul>
            <li>Örnek: <code>*.domain.local</code></li>
            <li>Wildcard kullanarak tüm alt domain'leri kapsayabilirsiniz</li>
        </ul>
    </li>
    <li><strong>Value</strong> alanını boş bırakabilirsiniz veya realm adını girebilirsiniz (örn: <code>DOMAIN.LOCAL</code>)</li>
    <li><strong>OK</strong> butonuna tıklayın</li>
    <li>Listede değerin eklendiğini doğrulayın</li>
    <li><strong>OK</strong> ile pencereyi kapatın</li>
</ol>

<div class="note">
    <strong>Not:</strong> Wildcard formatı (<code>*.domain.local</code>) kullanarak, domain'inizin 
    tüm alt domain'lerini ve hostname'lerini tek seferde allowlist'e ekleyebilirsiniz. 
    Örneğin <code>*.domain.local</code> değeri, <code>appname.domain.local</code>, 
    <code>server1.domain.local</code> gibi tüm hostname'leri kapsar.
</div>

<h4>Adım 5: GPO'yu Uygulama</h4>
<ol>
    <li>GPO Editor'ı kapatın</li>
    <li>Group Policy Management konsolunda, oluşturduğunuz veya düzenlediğiniz GPO'yu seçin</li>
    <li>GPO'yu uygulamak istediğiniz OU (Organizational Unit) veya domain'e sağ tıklayın</li>
    <li><strong>Link an existing GPO...</strong> seçeneğini seçin</li>
    <li>Oluşturduğunuz GPO'yu seçin ve <strong>OK</strong> butonuna tıklayın</li>
</ol>

<div class="important">
    <strong>Önemli:</strong> GPO'yu domain root'una link ederseniz, tüm domain'e uygulanır. 
    Sadece belirli bir OU'ya uygulamak istiyorsanız, o OU'ya link edin.
</div>

<h4>Adım 6: Group Policy Güncellemesini Zorlama</h4>
<p>GPO değişikliklerinin client makinelere uygulanması için:</p>

<h5>Yöntem 1: Client Makinelerde Manuel Güncelleme</h5>
<ol>
    <li>Her client makinede (Administrator olarak) Command Prompt veya PowerShell açın</li>
    <li>Aşağıdaki komutu çalıştırın:
<pre>
gpupdate /force
</pre>
    </li>
    <li>Komut tamamlandıktan sonra makineyi yeniden başlatın (önerilir):
<pre>
shutdown /r /t 0
</pre>
    </li>
</ol>

<h5>Yöntem 2: Otomatik Güncelleme Bekleme</h5>
<p>Group Policy otomatik olarak aşağıdaki zamanlarda güncellenir:</p>
<ul>
    <li>Domain'e katılan makineler: İlk başlatmada</li>
    <li>Mevcut makineler: Her 90-120 dakikada bir (rastgele)</li>
    <li>Makine yeniden başlatıldığında</li>
    <li>Kullanıcı oturum açtığında</li>
</ul>

<div class="warning">
    <strong>Uyarı:</strong> Otomatik güncelleme için beklemek yerine, <code>gpupdate /force</code> 
    komutunu çalıştırmak ve makineyi yeniden başlatmak daha hızlı sonuç verir.
</div>

<h4>Adım 7: Group Policy Uygulamasını Doğrulama</h4>
<p>GPO'nun başarıyla uygulandığını doğrulamak için:</p>

<h5>Yöntem 1: Registry Kontrolü</h5>
<ol>
    <li>Client makinede (Administrator olarak) <strong>Registry Editor</strong> açın (<code>regedit</code>)</li>
    <li>Aşağıdaki registry yoluna gidin:
<pre>
HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System\Kerberos
</pre>
    </li>
    <li><code>AllowTGTSessionKey</code> veya <code>AuthServerAllowlist</code> değerlerini kontrol edin</li>
    <li>Allowlist değerinin eklendiğini doğrulayın</li>
</ol>

<h5>Yöntem 2: Group Policy Results (RSoP) Kullanma</h5>
<ol>
    <li>Client makinede Command Prompt'u Administrator olarak açın</li>
    <li>Aşağıdaki komutu çalıştırın:
<pre>
gpresult /r
</pre>
    </li>
    <li>Çıktıda GPO'nun uygulandığını kontrol edin</li>
</ol>

<h5>Yöntem 3: PowerShell ile Kontrol</h5>
<ol>
    <li>Client makinede PowerShell'i Administrator olarak açın</li>
    <li>Aşağıdaki komutu çalıştırın:
<pre>
Get-ItemProperty -Path "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System\Kerberos" -ErrorAction SilentlyContinue
</pre>
    </li>
    <li>Allowlist değerlerini kontrol edin</li>
</ol>

<div class="note">
    <strong>Not:</strong> Group Policy ayarlarının client makinelere uygulanması biraz zaman 
    alabilir. Eğer ayarlar görünmüyorsa, <code>gpupdate /force</code> komutunu çalıştırıp 
    makineyi yeniden başlatmayı deneyin.
</div>

<h4>Adım 8: SSO Testi</h4>
<ol>
    <li>Group Policy uygulandıktan sonra, client makinede tarayıcıyı açın</li>
    <li>Uygulamanın URL'sine gidin (örn: <code>https://appname.domain.local</code>)</li>
    <li>SSO'nun otomatik olarak çalıştığını doğrulayın:
        <ul>
            <li>Kullanıcı adı/şifre formu gösterilmemeli</li>
            <li>Otomatik olarak giriş yapılmalı</li>
            <li>Popup çıkmamalı (domain-joined makinelerde)</li>
        </ul>
    </li>
</ol>

<div class="important">
    <strong>Önemli Hatırlatma:</strong> Group Policy ayarları uygulanmadan SSO çalışmayacaktır. 
    Tüm client makinelerde <code>gpupdate /force</code> komutunu çalıştırıp makineyi yeniden 
    başlattığınızdan emin olun.
</div>

<h2>4. Linux Sunucu Yapılandırması</h2>

<h3>4.1 Kerberos Client Kurulumu</h3>
<p>RHEL/CentOS için:</p>
<pre>
sudo yum install krb5-workstation krb5-libs
</pre>

<p>Ubuntu/Debian için:</p>
<pre>
sudo apt-get install krb5-user libkrb5-dev
</pre>

<h3>4.2 krb5.conf Yapılandırması</h3>
<p><code>/etc/krb5.conf</code> dosyasını düzenleyin:</p>
<pre>
[libdefaults]
    default_realm = DOMAIN.COM
    dns_lookup_realm = false
    dns_lookup_kdc = true
    ticket_lifetime = 24h
    renew_lifetime = 7d
    forwardable = true

[realms]
    DOMAIN.COM = {
        kdc = dc1.domain.com
        kdc = dc2.domain.com
        admin_server = dc1.domain.com
        default_domain = domain.com
    }

[domain_realm]
    .domain.com = DOMAIN.COM
    domain.com = DOMAIN.COM
</pre>

<div class="note">
    <strong>Not:</strong> <code>DOMAIN.COM</code> yerine kendi domain'inizi yazın. 
    KDC (Key Distribution Center) adreslerini domain controller'larınızın IP veya hostname'leri ile değiştirin.
</div>

<h3>4.3 Keytab Dosyasını Yükleme</h3>
<ol>
    <li>Keytab dosyasını Linux sunucuya aktarın (SCP, SFTP vb.)</li>
    <li>Dosyayı güvenli bir konuma yerleştirin:
<pre>
sudo mkdir -p /app/keytabs
sudo cp http.keytab /app/keytabs/
sudo chmod 600 /app/keytabs/http.keytab
sudo chown root:root /app/keytabs/http.keytab
</pre>
    </li>
    <li>Keytab dosyasını test edin:
<pre>
klist -kt /app/keytabs/http.keytab
</pre>
    </li>
</ol>

<h3>4.4 Kerberos Testi</h3>
<ol>
    <li>Keytab ile ticket almayı test edin:
<pre>
kinit -kt /app/keytabs/http.keytab HTTP/appname.domain.com@DOMAIN.COM
klist
</pre>
    </li>
    <li>Başarılı olursa, ticket görüntülenecektir</li>
</ol>

<h2>5. DataCop Uygulaması Yapılandırması</h2>

<h3>5.1 SSO Ayarlarını Yapılandırma</h3>
<ol>
    <li>DataCop Admin paneline giriş yapın</li>
    <li><strong>Güvenlik Ayarları</strong> sayfasına gidin</li>
    <li><strong>SSO Ayarları</strong> sekmesini açın</li>
    <li>Aşağıdaki bilgileri girin:
        <ul>
            <li><strong>Kerberos Realm:</strong> <code>DOMAIN.COM</code> (büyük harfle)</li>
            <li><strong>Service Principal Name (SPN):</strong> <code>HTTP/appname.domain.com</code></li>
            <li><strong>Keytab Path:</strong> <code>/app/keytabs/http.keytab</code></li>
        </ul>
    </li>
    <li><strong>SSO Aktif</strong> seçeneğini açın</li>
    <li><strong>Kaydet</strong> butonuna tıklayın</li>
</ol>

<h3>5.2 Keytab Dosyasını Yükleme (Web Arayüzü)</h3>
<ol>
    <li>SSO Ayarları sayfasında <strong>Keytab Yükle</strong> butonuna tıklayın</li>
    <li>Oluşturduğunuz <code>http.keytab</code> dosyasını seçin</li>
    <li>Yükleme tamamlandıktan sonra dosya <code>/app/keytabs/http.keytab</code> konumuna kaydedilecektir</li>
</ol>

<h3>5.3 SSO Yapılandırmasını Test Etme</h3>
<ol>
    <li>SSO Ayarları sayfasında <strong>Test Et</strong> butonuna tıklayın</li>
    <li>Test sonuçlarını kontrol edin:
        <ul>
            <li>✓ GSSAPI kütüphanesi yüklü</li>
            <li>✓ Keytab dosyası geçerli</li>
            <li>✓ Realm yapılandırılmış</li>
            <li>✓ SPN yapılandırılmış</li>
        </ul>
    </li>
</ol>

<h2>6. Sorun Giderme</h2>

<h3>6.1 Keytab Oluşturma Sorunları</h3>
<table>
    <tr>
        <th>Sorun</th>
        <th>Çözüm</th>
    </tr>
    <tr>
        <td>"SPN already exists" hatası</td>
        <td>Mevcut SPN'i kontrol edin: <code>setspn -Q HTTP/appname.domain.com</code><br>
        Gerekirse mevcut SPN'i silin: <code>setspn -D HTTP/appname.domain.com DOMAIN\\user</code></td>
    </tr>
    <tr>
        <td>Keytab oluşturulamıyor</td>
        <td>Service account şifresinin doğru olduğundan emin olun<br>
        Domain Administrator yetkilerine sahip olduğunuzu kontrol edin</td>
    </tr>
    <tr>
        <td>Keytab Linux'ta çalışmıyor</td>
        <td>Keytab'in doğru şifreleme algoritmalarını içerdiğinden emin olun<br>
        <code>-crypto ALL</code> parametresini kullanın</td>
    </tr>
</table>

<h3>6.2 Kerberos Bağlantı Sorunları</h3>
<table>
    <tr>
        <th>Sorun</th>
        <th>Çözüm</th>
    </tr>
    <tr>
        <td>"Cannot contact KDC" hatası</td>
        <td>krb5.conf dosyasındaki KDC adreslerini kontrol edin<br>
        DNS çözümlemesinin çalıştığından emin olun<br>
        Firewall kurallarını kontrol edin (port 88, 464)</td>
    </tr>
    <tr>
        <td>"Clock skew too great" hatası</td>
        <td>Linux sunucunun saatini NTP ile senkronize edin<br>
        <code>sudo chronyd sync</code> veya <code>sudo ntpdate -s time.nist.gov</code></td>
    </tr>
    <tr>
        <td>Keytab ile ticket alınamıyor</td>
        <td>Keytab dosyasının izinlerini kontrol edin (600)<br>
        SPN formatının doğru olduğundan emin olun</td>
    </tr>
</table>

<h3>6.3 SSO Test Başarısız</h3>
<ol>
    <li>Backend loglarını kontrol edin:
<pre>
docker compose logs fastapi-backend | grep -i kerberos
</pre>
    </li>
    <li>GSSAPI kütüphanesinin yüklü olduğunu kontrol edin:
<pre>
docker compose exec fastapi-backend python -c "import gssapi; print('OK')"
</pre>
    </li>
    <li>Keytab dosyasının erişilebilir olduğunu kontrol edin:
<pre>
docker compose exec fastapi-backend ls -la /app/keytabs/http.keytab
</pre>
    </li>
</ol>

<h2>7. Güvenlik Önerileri</h2>
<ul>
    <li>Service account şifresini güçlü tutun (en az 20 karakter, karmaşık)</li>
    <li>Keytab dosyasını sadece gerekli kullanıcıların okuyabileceği şekilde ayarlayın (chmod 600)</li>
    <li>Keytab dosyasını version control sistemine eklemeyin</li>
    <li>Service account'u sadece SSO için kullanın, başka amaçlarla kullanmayın</li>
    <li>Düzenli olarak service account şifresini değiştirin ve yeni keytab oluşturun</li>
    <li>SSO test sonuçlarını düzenli olarak kontrol edin</li>
</ul>

<h2>8. Ek Kaynaklar</h2>
<ul>
    <li>Kerberos dokümantasyonu: <code>man krb5.conf</code></li>
    <li>Microsoft SPN dokümantasyonu: https://docs.microsoft.com/en-us/windows/win32/ad/service-principal-names</li>
    <li>ktpass komutu yardımı: <code>ktpass /?</code></li>
</ul>
"""
    
    def _get_sso_admin_content_en(self) -> str:
        """English SSO admin documentation"""
        return """
<h2>1. Overview</h2>
<p>
    This guide describes the steps required to configure Single Sign-On (SSO) in the DataCop 
    application. SSO enables automatic login from Windows computers joined to the Active Directory domain.
</p>

<div class="important">
    <strong>Important:</strong> These operations require Domain Administrator privileges. 
    Work in coordination with your AD administrator.
</div>

<h2>2. System Requirements</h2>
<ul>
    <li>Active Directory Domain Controller access</li>
    <li>Windows Server (to create SPN and keytab)</li>
    <li>Linux server (where DataCop backend runs)</li>
    <li>Kerberos client tools (on Linux)</li>
    <li>Domain Administrator or Service Account creation privileges</li>
</ul>

<h2>3. Active Directory Configuration</h2>

<h3>3.1 Creating a Service Account (Recommended)</h3>
<p>It is recommended to create a dedicated service account for SSO:</p>
<ol>
    <li>Open Active Directory Users and Computers</li>
    <li>Create a new user (e.g., <code>svc-datacop</code>)</li>
    <li>Set the following properties:
        <ul>
            <li><strong>User cannot change password</strong> - Checked</li>
            <li><strong>Password never expires</strong> - Checked</li>
            <li><strong>Account is trusted for delegation</strong> - Checked (optional)</li>
        </ul>
    </li>
    <li>Set a strong password and save it</li>
</ol>

<div class="note">
    <strong>Note:</strong> Store the service account password securely. 
    You will need this password when creating the keytab.
</div>

<h3>3.2 Creating Service Principal Name (SPN)</h3>
<p>SPN is required for Kerberos authentication. Format: <code>HTTP/hostname.domain.com</code></p>

<h4>Method 1: Using setspn Command (PowerShell or CMD)</h4>
<pre>
# Create SPN for service account
setspn -A HTTP/appname.domain.com DOMAIN\\svc-datacop

# Verify SPN was created
setspn -L DOMAIN\\svc-datacop
</pre>

<h4>Method 2: Using ADSI Edit</h4>
<ol>
    <li>Open ADSI Edit</li>
    <li>Find the service account</li>
    <li>Right-click → Properties</li>
    <li>Edit the <code>servicePrincipalName</code> property</li>
    <li>Add <code>HTTP/appname.domain.com</code></li>
</ol>

<div class="warning">
    <strong>Warning:</strong> SPN format is critical. Hostname and domain name must match exactly. 
    Example: <code>HTTP/appname.domain.local</code>
</div>

<h3>3.3 Creating Keytab File</h3>
<p>The keytab file is used for Kerberos authentication on the Linux server.</p>

<h4>Using ktpass on Windows Server</h4>
<ol>
    <li><strong>Remote Server Administration Tools (RSAT)</strong> must be installed on Windows Server</li>
    <li>Open Command Prompt as <strong>Administrator</strong></li>
    <li>Run the following command:
<pre>
ktpass -princ HTTP/appname.domain.com@DOMAIN.COM ^
       -mapuser DOMAIN\\svc-datacop ^
       -pass PASSWORD ^
       -out C:\\temp\\http.keytab ^
       -crypto ALL ^
       -ptype KRB5_NT_PRINCIPAL
</pre>
    </li>
    <li>Command parameters:
        <ul>
            <li><code>-princ</code>: Service Principal Name (realm in uppercase)</li>
            <li><code>-mapuser</code>: Service account (in DOMAIN\\username format)</li>
            <li><code>-pass</code>: Service account password</li>
            <li><code>-out</code>: Path where keytab file will be saved</li>
            <li><code>-crypto ALL</code>: Support all encryption algorithms</li>
        </ul>
    </li>
</ol>

<h4>Alternative: Using ktutil on Linux</h4>
<p>If you don't have Windows Server access, you can also create keytab on Linux:</p>
<ol>
    <li>Install Kerberos client tools: <code>yum install krb5-workstation</code></li>
    <li>Get ticket with service account password:
<pre>
kinit svc-datacop@DOMAIN.COM
</pre>
    </li>
    <li>Create keytab:
<pre>
ktutil
addent -password -p HTTP/appname.domain.com@DOMAIN.COM -k 1 -e aes256-cts-hmac-sha1-96
addent -password -p HTTP/appname.domain.com@DOMAIN.COM -k 1 -e aes128-cts-hmac-sha1-96
wkt http.keytab
quit
</pre>
    </li>
</ol>

<div class="important">
    <strong>Security:</strong> Keytab files contain sensitive information. After creating, 
    transfer securely to Linux server and delete the copy on Windows.
</div>

<h3>3.4 Group Policy Configuration (Required)</h3>
<p>
    On Windows 10/11 and Windows Server 2016+ systems, the <strong>Authentication Server Allowlist</strong> setting in Group Policy must be configured for Kerberos authentication to work. Without this setting, client machines cannot log in with SSO.
</p>

<div class="warning">
    <strong>Critical:</strong> This step is required for SSO to work. SSO will not be successful without this Group Policy configuration.
</div>

<h4>Step 1: Opening Group Policy Management Console</h4>
<ol>
    <li>Work on a Domain Controller or a Windows Server/Client with Group Policy Management Tools installed</li>
    <li>Open the Group Policy Management Console:
        <ul>
            <li>On Windows Server: <strong>Server Manager</strong> → <strong>Tools</strong> → <strong>Group Policy Management</strong></li>
            <li>On Windows Client: If RSAT is installed, <strong>Start</strong> → <strong>Windows Administrative Tools</strong> → <strong>Group Policy Management</strong></li>
        </ul>
    </li>
</ol>

<h4>Step 2: Creating or Editing Group Policy Object (GPO)</h4>
<ol>
    <li>In the Group Policy Management Console, expand your domain</li>
    <li>Right-click to edit an existing GPO: <strong>Edit</strong></li>
    <li>Or create a new GPO:
        <ul>
            <li>Right-click on the <strong>Group Policy Objects</strong> folder</li>
            <li>Select <strong>New</strong></li>
            <li>Give the GPO a name (e.g., <code>DataCop SSO Configuration</code>)</li>
            <li>Click <strong>OK</strong></li>
        </ul>
    </li>
</ol>

<h4>Step 3: Configuring Authentication Server Allowlist Settings</h4>
<ol>
    <li>In GPO Editor, follow this path:
        <ul>
            <li><strong>Computer Configuration</strong> → <strong>Policies</strong> → <strong>Administrative Templates</strong> → <strong>System</strong> → <strong>Kerberos</strong></li>
        </ul>
    </li>
    <li>Find the setting called <strong>Specify Kerberos client realm settings</strong> or <strong>Specify authentication server allowlist</strong></li>
    <li>If these settings are not visible:
        <ul>
            <li>On Windows 10/11 and Windows Server 2019+, the setting <strong>Specify authentication server allowlist</strong> is available under <strong>System</strong> → <strong>Kerberos</strong></li>
            <li>For older versions: Use the setting <strong>Specify Kerberos client realm settings</strong> under <strong>System</strong> → <strong>Kerberos</strong></li>
        </ul>
    </li>
    <li>Double-click to open it</li>
    <li>Select <strong>Enabled</strong></li>
    <li>Click <strong>Show...</strong></li>
</ol>

<h4>Step 4: Adding the Domain Allowlist Value</h4>
<ol>
    <li>In the opened <strong>Show Contents</strong> window:</li>
    <li>Click <strong>Add...</strong></li>
    <li><strong>Value name</strong> field: Enter your domain in wildcard format:
        <ul>
            <li>Example: <code>*.domain.local</code></li>
            <li>You can use wildcard to add all sub-domains and hostnames in one go</li>
        </ul>
    </li>
    <li><strong>Value</strong> field: You can leave it empty or enter the realm name (e.g., <code>DOMAIN.LOCAL</code>)</li>
    <li>Click <strong>OK</strong></li>
    <li>Verify that the value is added to the list</li>
    <li>Click <strong>OK</strong> to close the window</li>
</ol>

<div class="note">
    <strong>Note:</strong> Using wildcard format (<code>*.domain.local</code>) allows you to add all sub-domains and hostnames of your domain to the allowlist in one go. For example, the value <code>*.domain.local</code> covers <code>appname.domain.local</code>, <code>server1.domain.local</code>, and all other hostnames.
</div>

<h4>Step 5: Applying the GPO</h4>
<ol>
    <li>Close GPO Editor</li>
    <li>In the Group Policy Management Console, select the GPO you created or edited</li>
    <li>Right-click on the OU (Organizational Unit) or domain to which you want to apply the GPO</li>
    <li>Select <strong>Link an existing GPO...</strong></li>
    <li>Select the GPO you created and click <strong>OK</strong></li>
</ol>

<div class="important">
    <strong>Important:</strong> If you link the GPO to the domain root, it will apply to the entire domain. If you want to apply it only to a specific OU, link it to that OU.
</div>

<h4>Step 6: Forcing Group Policy Updates</h4>
<p>To ensure that GPO changes are applied to client machines:</p>

<h5>Method 1: Manual Update on Client Machines</h5>
<ol>
    <li>Open Command Prompt or PowerShell on each client machine (as Administrator)</li>
    <li>Run the following command:
<pre>
gpupdate /force
</pre>
    </li>
    <li>After the command completes, restart the machine (recommended):
<pre>
shutdown /r /t 0
</pre>
    </li>
</ol>

<h5>Method 2: Automatic Update Waiting</h5>
<p>Group Policy is automatically updated at the following times:</p>
<ul>
    <li>Machines joined to the domain: On first boot</li>
    <li>Existing machines: Every 90-120 minutes (randomly)</li>
    <li>When the machine is restarted</li>
    <li>When a user logs in</li>
</ul>

<div class="warning">
    <strong>Warning:</strong> Instead of waiting for automatic updates, running <code>gpupdate /force</code> and restarting the machine is faster.
</div>

<h4>Step 7: Verifying Group Policy Application</h4>
<p>To verify that the GPO has been applied successfully:</p>

<h5>Method 1: Registry Check</h5>
<ol>
    <li>Open Registry Editor on the client machine (as Administrator): <code>regedit</code></li>
    <li>Navigate to this registry path:
<pre>
HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System\Kerberos
</pre>
    </li>
    <li>Check for values like <code>AllowTGTSessionKey</code> or <code>AuthServerAllowlist</code></li>
    <li>Verify that the Allowlist value is added</li>
</ol>

<h5>Method 2: Using Group Policy Results (RSoP)</h5>
<ol>
    <li>Open Command Prompt on the client machine as Administrator</li>
    <li>Run the following command:
<pre>
gpresult /r
</pre>
    </li>
    <li>Check if the GPO is applied in the output</li>
</ol>

<h5>Method 3: PowerShell Check</h5>
<ol>
    <li>Open PowerShell on the client machine as Administrator</li>
    <li>Run the following command:
<pre>
Get-ItemProperty -Path "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System\Kerberos" -ErrorAction SilentlyContinue
</pre>
    </li>
    <li>Check the Allowlist values</li>
</ol>

<div class="note">
    <strong>Note:</strong> Group Policy settings may take a little time to apply to client machines. If settings are not visible, try running <code>gpupdate /force</code> and restarting the machine.
</div>

<h4>Step 8: SSO Test</h4>
<ol>
    <li>After Group Policy is applied, open your browser on the client machine</li>
    <li>Navigate to the application's URL (e.g., <code>https://appname.domain.local</code>)</li>
    <li>Verify that SSO works automatically:
        <ul>
            <li>Username/password form should not be displayed</li>
            <li>Should log in automatically</li>
            <li>No popup should appear (on domain-joined machines)</li>
        </ul>
    </li>
</ol>

<div class="important">
    <strong>Important Reminder:</strong> SSO will not work without Group Policy settings. Ensure that <code>gpupdate /force</code> is run on all client machines and the machine is restarted.
</div>

<h2>4. Linux Server Configuration</h2>

<h3>4.1 Installing Kerberos Client</h3>
<p>For RHEL/CentOS:</p>
<pre>
sudo yum install krb5-workstation krb5-libs
</pre>

<p>For Ubuntu/Debian:</p>
<pre>
sudo apt-get install krb5-user libkrb5-dev
</pre>

<h3>4.2 Configuring krb5.conf</h3>
<p>Edit the <code>/etc/krb5.conf</code> file:</p>
<pre>
[libdefaults]
    default_realm = DOMAIN.COM
    dns_lookup_realm = false
    dns_lookup_kdc = true
    ticket_lifetime = 24h
    renew_lifetime = 7d
    forwardable = true

[realms]
    DOMAIN.COM = {
        kdc = dc1.domain.com
        kdc = dc2.domain.com
        admin_server = dc1.domain.com
        default_domain = domain.com
    }

[domain_realm]
    .domain.com = DOMAIN.COM
    domain.com = DOMAIN.COM
</pre>

<div class="note">
    <strong>Note:</strong> Replace <code>DOMAIN.COM</code> with your own domain. 
    Replace KDC (Key Distribution Center) addresses with your domain controllers' IPs or hostnames.
</div>

<h3>4.3 Uploading Keytab File</h3>
<ol>
    <li>Transfer keytab file to Linux server (SCP, SFTP, etc.)</li>
    <li>Place file in a secure location:
<pre>
sudo mkdir -p /app/keytabs
sudo cp http.keytab /app/keytabs/
sudo chmod 600 /app/keytabs/http.keytab
sudo chown root:root /app/keytabs/http.keytab
</pre>
    </li>
    <li>Test keytab file:
<pre>
klist -kt /app/keytabs/http.keytab
</pre>
    </li>
</ol>

<h3>4.4 Testing Kerberos</h3>
<ol>
    <li>Test getting ticket with keytab:
<pre>
kinit -kt /app/keytabs/http.keytab HTTP/appname.domain.com@DOMAIN.COM
klist
</pre>
    </li>
    <li>If successful, ticket will be displayed</li>
</ol>

<h2>5. DataCop Application Configuration</h2>

<h3>5.1 Configuring SSO Settings</h3>
<ol>
    <li>Log in to DataCop Admin panel</li>
    <li>Go to <strong>Security Settings</strong> page</li>
    <li>Open <strong>SSO Settings</strong> tab</li>
    <li>Enter the following information:
        <ul>
            <li><strong>Kerberos Realm:</strong> <code>DOMAIN.COM</code> (uppercase)</li>
            <li><strong>Service Principal Name (SPN):</strong> <code>HTTP/appname.domain.com</code></li>
            <li><strong>Keytab Path:</strong> <code>/app/keytabs/http.keytab</code></li>
        </ul>
    </li>
    <li>Enable <strong>SSO Enabled</strong> option</li>
    <li>Click <strong>Save</strong> button</li>
</ol>

<h3>5.2 Uploading Keytab File (Web Interface)</h3>
<ol>
    <li>Click <strong>Upload Keytab</strong> button on SSO Settings page</li>
    <li>Select the <code>http.keytab</code> file you created</li>
    <li>After upload completes, file will be saved to <code>/app/keytabs/http.keytab</code></li>
</ol>

<h3>5.3 Testing SSO Configuration</h3>
<ol>
    <li>Click <strong>Test</strong> button on SSO Settings page</li>
    <li>Check test results:
        <ul>
            <li>✓ GSSAPI library installed</li>
            <li>✓ Keytab file valid</li>
            <li>✓ Realm configured</li>
            <li>✓ SPN configured</li>
        </ul>
    </li>
</ol>

<h2>6. Troubleshooting</h2>

<h3>6.1 Keytab Creation Issues</h3>
<table>
    <tr>
        <th>Issue</th>
        <th>Solution</th>
    </tr>
    <tr>
        <td>"SPN already exists" error</td>
        <td>Check existing SPN: <code>setspn -Q HTTP/appname.domain.com</code><br>
        If needed, delete existing SPN: <code>setspn -D HTTP/appname.domain.com DOMAIN\\user</code></td>
    </tr>
    <tr>
        <td>Cannot create keytab</td>
        <td>Ensure service account password is correct<br>
        Verify you have Domain Administrator privileges</td>
    </tr>
    <tr>
        <td>Keytab doesn't work on Linux</td>
        <td>Ensure keytab contains correct encryption algorithms<br>
        Use <code>-crypto ALL</code> parameter</td>
    </tr>
</table>

<h3>6.2 Kerberos Connection Issues</h3>
<table>
    <tr>
        <th>Issue</th>
        <th>Solution</th>
    </tr>
    <tr>
        <td>"Cannot contact KDC" error</td>
        <td>Check KDC addresses in krb5.conf file<br>
        Ensure DNS resolution works<br>
        Check firewall rules (ports 88, 464)</td>
    </tr>
    <tr>
        <td>"Clock skew too great" error</td>
        <td>Synchronize Linux server time with NTP<br>
        <code>sudo chronyd sync</code> or <code>sudo ntpdate -s time.nist.gov</code></td>
    </tr>
    <tr>
        <td>Cannot get ticket with keytab</td>
        <td>Check keytab file permissions (600)<br>
        Ensure SPN format is correct</td>
    </tr>
</table>

<h3>6.3 SSO Test Failed</h3>
<ol>
    <li>Check backend logs:
<pre>
docker compose logs fastapi-backend | grep -i kerberos
</pre>
    </li>
    <li>Verify GSSAPI library is installed:
<pre>
docker compose exec fastapi-backend python -c "import gssapi; print('OK')"
</pre>
    </li>
    <li>Check keytab file is accessible:
<pre>
docker compose exec fastapi-backend ls -la /app/keytabs/http.keytab
</pre>
    </li>
</ol>

<h2>7. Security Recommendations</h2>
<ul>
    <li>Keep service account password strong (at least 20 characters, complex)</li>
    <li>Set keytab file permissions so only necessary users can read (chmod 600)</li>
    <li>Do not add keytab file to version control system</li>
    <li>Use service account only for SSO, don't use for other purposes</li>
    <li>Regularly change service account password and create new keytab</li>
    <li>Regularly check SSO test results</li>
</ul>

<h2>8. Additional Resources</h2>
<ul>
    <li>Kerberos documentation: <code>man krb5.conf</code></li>
    <li>Microsoft SPN documentation: https://docs.microsoft.com/en-us/windows/win32/ad/service-principal-names</li>
    <li>ktpass command help: <code>ktpass /?</code></li>
</ul>
"""
    
    def _get_general_setup_content_tr(self) -> str:
        """Turkish general setup guide content"""
        return """
<h2>1. Uygulama Hakkında</h2>
<p>
    Bu uygulama, VMware vCenter ortamlarında sanal makine (VM) yönetimi, izleme ve otomasyon 
    işlemlerini gerçekleştirmek için tasarlanmış kurumsal bir platformdur. Uygulama, kullanıcı 
    yönetimi, yetkilendirme, güvenlik ve performans izleme özellikleri sunar.
</p>

<h3>1.1 Temel Özellikler</h3>
<ul>
    <li><strong>VM Yönetimi:</strong> VM'lerin listelenmesi, güç yönetimi, snapshot işlemleri, ISO mount/disconnect</li>
    <li><strong>vCenter Entegrasyonu:</strong> Çoklu vCenter desteği, otomatik senkronizasyon</li>
    <li><strong>IAM (Identity and Access Management):</strong> Active Directory entegrasyonu, kullanıcı/grup yönetimi, rol tabanlı erişim kontrolü</li>
    <li><strong>Performans İzleme:</strong> VM performans metrikleri, Grafana entegrasyonu</li>
    <li><strong>Güvenlik:</strong> SSO (Single Sign-On), MFA (Multi-Factor Authentication), audit logging</li>
</ul>

<h2>2. Sistem Gereksinimleri</h2>

<h3>2.1 Donanım Gereksinimleri</h3>
<table>
    <tr>
        <th>Kriter</th>
        <th>Minimum</th>
        <th>Önerilen</th>
    </tr>
    <tr>
        <td>CPU</td>
        <td>4 core</td>
        <td>8 core+</td>
    </tr>
    <tr>
        <td>RAM</td>
        <td>8GB</td>
        <td>16GB+</td>
    </tr>
    <tr>
        <td>Disk Alanı</td>
        <td>50GB boş</td>
        <td>100GB+ boş</td>
    </tr>
    <tr>
        <td>Network</td>
        <td>1 Gbps (internal)</td>
        <td>1 Gbps+ (internal)</td>
    </tr>
</table>

<h3>2.2 Yazılım Gereksinimleri</h3>
<ul>
    <li><strong>İşletim Sistemi:</strong> RHEL 9.4 veya uyumlu Linux dağıtımları</li>
    <li><strong>Docker:</strong> 24.0+</li>
    <li><strong>Docker Compose:</strong> V2 plugin</li>
    <li><strong>OpenSSL:</strong> 1.1.1+ (şifre/key generation için, genelde varsayılan olarak kuruludur)</li>
    <li><strong>Python:</strong> 3.9+ (önerilir, ENCRYPTION_KEY generation için, container içinde 3.11+ kullanılır)</li>
    <li><strong>Node.js:</strong> 18+ (frontend için, container içinde)</li>
</ul>

<h3>2.3 Dış Bağımlılıklar</h3>
<ul>
    <li><strong>VMware vCenter:</strong> vCenter Server erişimi (opsiyonel, VM yönetimi için)</li>
    <li><strong>Active Directory:</strong> AD Server erişimi (opsiyonel, IAM için)</li>
    <li><strong>SMTP Server:</strong> E-posta gönderimi için (opsiyonel)</li>
    <li><strong>DNS:</strong> Hostname çözümleme (önerilir)</li>
</ul>

<h2>3. Port Gereksinimleri</h2>

<h3>3.1 Dış Portlar (External Access)</h3>
<table>
    <tr>
        <th>Port</th>
        <th>Servis</th>
        <th>Source</th>
        <th>Destination</th>
        <th>Protocol</th>
        <th>Açıklama</th>
    </tr>
    <tr>
        <td>80</td>
        <td>HTTP</td>
        <td>Client (Browser)</td>
        <td>Nginx Container</td>
        <td>TCP</td>
        <td>HTTPS'e yönlendirme</td>
    </tr>
    <tr>
        <td>443</td>
        <td>HTTPS</td>
        <td>Client (Browser)</td>
        <td>Nginx Container</td>
        <td>TCP</td>
        <td>Ana uygulama erişimi</td>
    </tr>
</table>

<h3>3.2 vCenter Bağlantı Portları</h3>
<table>
    <tr>
        <th>Port</th>
        <th>Servis</th>
        <th>Source</th>
        <th>Destination</th>
        <th>Protocol</th>
        <th>Açıklama</th>
    </tr>
    <tr>
        <td>443</td>
        <td>vCenter API</td>
        <td>Backend Container</td>
        <td>vCenter Server</td>
        <td>TCP/HTTPS</td>
        <td>vCenter API bağlantıları (outbound)</td>
    </tr>
</table>

<h3>3.3 Active Directory Bağlantı Portları</h3>
<table>
    <tr>
        <th>Port</th>
        <th>Servis</th>
        <th>Source</th>
        <th>Destination</th>
        <th>Protocol</th>
        <th>Açıklama</th>
    </tr>
    <tr>
        <td>389</td>
        <td>LDAP</td>
        <td>Backend Container</td>
        <td>AD Server</td>
        <td>TCP</td>
        <td>LDAP sorguları (outbound)</td>
    </tr>
    <tr>
        <td>636</td>
        <td>LDAPS</td>
        <td>Backend Container</td>
        <td>AD Server</td>
        <td>TCP/TLS</td>
        <td>Güvenli LDAP sorguları (outbound, SSL kullanılıyorsa)</td>
    </tr>
    <tr>
        <td>88</td>
        <td>Kerberos</td>
        <td>Backend Container</td>
        <td>AD Server (KDC)</td>
        <td>TCP/UDP</td>
        <td>Kerberos authentication (SSO için, outbound)</td>
    </tr>
    <tr>
        <td>464</td>
        <td>Kerberos Password</td>
        <td>Backend Container</td>
        <td>AD Server (KDC)</td>
        <td>TCP/UDP</td>
        <td>Kerberos password change (SSO için, outbound)</td>
    </tr>
</table>

<h3>3.4 SMTP Bağlantı Portları</h3>
<table>
    <tr>
        <th>Port</th>
        <th>Servis</th>
        <th>Source</th>
        <th>Destination</th>
        <th>Protocol</th>
        <th>Açıklama</th>
    </tr>
    <tr>
        <td>25</td>
        <td>SMTP</td>
        <td>Backend Container</td>
        <td>SMTP Server</td>
        <td>TCP</td>
        <td>E-posta gönderimi (outbound)</td>
    </tr>
    <tr>
        <td>587</td>
        <td>SMTP (TLS)</td>
        <td>Backend Container</td>
        <td>SMTP Server</td>
        <td>TCP/TLS</td>
        <td>Güvenli e-posta gönderimi (outbound, STARTTLS)</td>
    </tr>
    <tr>
        <td>465</td>
        <td>SMTP (SSL)</td>
        <td>Backend Container</td>
        <td>SMTP Server</td>
        <td>TCP/SSL</td>
        <td>Güvenli e-posta gönderimi (outbound, SSL)</td>
    </tr>
</table>

<h3>3.5 Internal Portlar (Container Network)</h3>
<table>
    <tr>
        <th>Port</th>
        <th>Servis</th>
        <th>Source</th>
        <th>Destination</th>
        <th>Protocol</th>
        <th>Açıklama</th>
    </tr>
    <tr>
        <td>8000</td>
        <td>Backend API</td>
        <td>Nginx Container</td>
        <td>Backend Container</td>
        <td>TCP</td>
        <td>API istekleri (internal)</td>
    </tr>
    <tr>
        <td>3000</td>
        <td>Frontend</td>
        <td>Nginx Container</td>
        <td>Frontend Container</td>
        <td>TCP</td>
        <td>Frontend istekleri (internal)</td>
    </tr>
    <tr>
        <td>5432</td>
        <td>PostgreSQL (Auth)</td>
        <td>Backend Container</td>
        <td>PostgreSQL Container</td>
        <td>TCP</td>
        <td>Ana veritabanı (internal)</td>
    </tr>
    <tr>
        <td>5433</td>
        <td>PostgreSQL (Grafana)</td>
        <td>Grafana Container</td>
        <td>PostgreSQL Container</td>
        <td>TCP</td>
        <td>Grafana veritabanı (internal)</td>
    </tr>
    <tr>
        <td>5434</td>
        <td>PostgreSQL (Grafana VMware)</td>
        <td>Grafana Container</td>
        <td>PostgreSQL Container</td>
        <td>TCP</td>
        <td>Grafana VMware veritabanı (internal)</td>
    </tr>
    <tr>
        <td>6379</td>
        <td>Redis</td>
        <td>Backend, Celery Containers</td>
        <td>Redis Container</td>
        <td>TCP</td>
        <td>Cache ve queue (internal)</td>
    </tr>
    <tr>
        <td>9090</td>
        <td>Prometheus</td>
        <td>Grafana Container</td>
        <td>Prometheus Container</td>
        <td>TCP</td>
        <td>Metrik sorguları (internal)</td>
    </tr>
    <tr>
        <td>9091</td>
        <td>Prometheus VMware</td>
        <td>Grafana Container</td>
        <td>Prometheus VMware Container</td>
        <td>TCP</td>
        <td>VMware metrik sorguları (internal)</td>
    </tr>
</table>

<h2>4. Ortam Hazırlığı</h2>

<h3>4.1 İşletim Sistemi Kurulumu</h3>
<p>
    Uygulama, RHEL 9.4 veya uyumlu Linux dağıtımları üzerinde çalışır. 
    Kurulum öncesi aşağıdaki adımları takip edin:
</p>

<h4>4.1.1 İşletim Sistemi Seçimi</h4>
<ul>
    <li><strong>Önerilen:</strong> RHEL 9.4 veya CentOS Stream 9</li>
    <li><strong>Alternatif:</strong> Rocky Linux 9, AlmaLinux 9 veya uyumlu dağıtımlar</li>
    <li><strong>Minimum:</strong> RHEL 9.0+ veya uyumlu dağıtımlar</li>
</ul>

<h4>4.1.2 İşletim Sistemi Kurulumu</h4>
<ol>
    <li>Sunucuya RHEL 9.4 veya uyumlu dağıtımı kurun</li>
    <li>Kurulum sırasında aşağıdaki paket gruplarını seçin:
        <ul>
            <li>Base System → Base</li>
            <li>Base System → Network Tools</li>
            <li>Development → Development Tools (opsiyonel, debug için)</li>
        </ul>
    </li>
    <li>Root şifresi belirleyin ve kaydedin</li>
    <li>Network yapılandırmasını tamamlayın (IP, subnet, gateway, DNS)</li>
    <li>Hostname ayarlayın (örn: appname.domain.local)</li>
</ol>

<h3>4.2 İşletim Sistemi Güncelleme</h3>
<p>
    Kurulum sonrası sistem güncellemelerini yapın:
</p>

<h4>4.2.1 RHEL/CentOS/Rocky Linux/AlmaLinux</h4>
<pre>
# Sistem güncellemelerini kontrol et
sudo dnf check-update

# Tüm güncellemeleri yükle
sudo dnf update -y

# Sistem yeniden başlatma (gerekirse)
sudo reboot
</pre>

<h4>4.2.2 Güncelleme Sonrası Kontroller</h4>
<ul>
    <li>Kernel versiyonunu kontrol edin: <code>uname -r</code></li>
    <li>Sistem versiyonunu kontrol edin: <code>cat /etc/os-release</code></li>
    <li>Network bağlantısını test edin: <code>ping 8.8.8.8</code></li>
    <li>DNS çözümlemesini test edin: <code>nslookup google.com</code></li>
</ul>

<h3>4.3 Docker Kurulumu</h3>
<p>
    Uygulama Docker ve Docker Compose kullanır. Docker kurulumu aşağıdaki adımlarla yapılır:
</p>

<h4>4.3.1 Docker Repository Ekleme (RHEL/CentOS/Rocky Linux/AlmaLinux)</h4>
<pre>
# Eski Docker sürümlerini kaldır (varsa)
sudo dnf remove -y docker docker-client docker-client-latest docker-common docker-latest docker-latest-logrotate docker-logrotate docker-engine

# Docker repository ekle
sudo dnf config-manager --add-repo https://download.docker.com/linux/centos/docker-ce.repo

# Repository'yi etkinleştir
sudo dnf config-manager --enable docker-ce-stable
</pre>

<h4>4.3.2 Docker Engine Kurulumu</h4>
<pre>
# Docker Engine 24.0+ kurulumu
sudo dnf install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin

# Docker servisini başlat
sudo systemctl start docker

# Docker servisini otomatik başlatma için etkinleştir
sudo systemctl enable docker

# Docker versiyonunu kontrol et
docker --version
</pre>

<div class="note">
    <strong>Not:</strong> Docker versiyonu 24.0 veya üzeri olmalıdır. 
    Eğer daha eski bir versiyon kurulduysa, repository'yi güncelleyip tekrar kurulum yapın.
</div>

<h4>4.3.3 Docker Compose V2 Kurulumu</h4>
<p>
    Docker Compose V2, Docker Compose plugin olarak Docker Engine ile birlikte kurulur. 
    Kurulum kontrolü:
</p>
<pre>
# Docker Compose versiyonunu kontrol et
docker compose version

# Çıktı: Docker Compose version v2.x.x olmalı
</pre>

<div class="note">
    <strong>Not:</strong> Eğer <code>docker compose</code> komutu çalışmıyorsa, 
    <code>docker-compose-plugin</code> paketini tekrar kurun.
</div>

<h4>4.3.4 Docker Kurulum Doğrulama</h4>
<pre>
# Docker servisinin çalıştığını kontrol et
sudo systemctl status docker

# Docker test container'ı çalıştır
sudo docker run hello-world

# Docker Compose test
docker compose version
</pre>

<h3>4.4 Ek Paket Kurulumları</h3>
<p>
    Uygulama kurulumu için gerekli ek paketler:
</p>

<h4>4.4.1 Temel Paketler</h4>
<pre>
# Bash (genelde varsayılan olarak kurulu)
bash --version

# OpenSSL (genelde varsayılan olarak kurulu)
openssl version

# Python 3 (opsiyonel ama önerilir)
sudo dnf install -y python3 python3-pip
python3 --version
</pre>

<h4>4.4.2 rsyslog Kurulumu (Audit Loglar İçin)</h4>
<pre>
# rsyslog kurulumu
sudo dnf install -y rsyslog

# rsyslog servisini başlat
sudo systemctl start rsyslog

# rsyslog servisini otomatik başlatma için etkinleştir
sudo systemctl enable rsyslog

# rsyslog durumunu kontrol et
sudo systemctl status rsyslog
</pre>

<h3>4.5 Firewall Yapılandırması</h3>
<p>
    Uygulama için gerekli portları firewall'da açın:
</p>

<h4>4.5.1 Firewall Servisi Kontrolü</h4>
<pre>
# Firewall durumunu kontrol et
sudo systemctl status firewalld

# Firewall aktif değilse başlat
sudo systemctl start firewalld
sudo systemctl enable firewalld
</pre>

<h4>4.5.2 Port Açma</h4>
<pre>
# HTTP portu (80)
sudo firewall-cmd --permanent --add-service=http
sudo firewall-cmd --permanent --add-port=80/tcp

# HTTPS portu (443)
sudo firewall-cmd --permanent --add-service=https
sudo firewall-cmd --permanent --add-port=443/tcp

# Firewall kurallarını yeniden yükle
sudo firewall-cmd --reload

# Açık portları kontrol et
sudo firewall-cmd --list-ports
sudo firewall-cmd --list-services
</pre>

<div class="note">
    <strong>Not:</strong> Internal portlar (8000, 3000, 5432, vb.) firewall'da açılmasına gerek yoktur. 
    Bu portlar sadece container network içinde kullanılır.
</div>

<h3>4.6 SELinux Yapılandırması (Opsiyonel)</h3>
<p>
    SELinux aktifse, uygulama için gerekli izinleri ayarlayın:
</p>
<pre>
# SELinux durumunu kontrol et
getenforce

# SELinux'u permissive moda al (test için)
sudo setenforce 0

# Kalıcı olarak permissive moda al (opsiyonel)
sudo sed -i 's/SELINUX=enforcing/SELINUX=permissive/' /etc/selinux/config
</pre>

<div class="warning">
    <strong>Uyarı:</strong> Production ortamında SELinux'u tamamen kapatmak yerine, 
    gerekli policy'leri oluşturmanız önerilir.
</div>

<h2>5. Uygulama Kurulumu</h2>

<h3>5.1 Kurulum Öncesi Kontroller</h3>
<p>
    Uygulama kurulumuna başlamadan önce aşağıdaki kontrolleri yapın:
</p>

<h4>5.1.1 Otomatik Kontrol Script'i (Önerilen)</h4>
<p>
    Tüm ön gereksinimleri otomatik olarak kontrol etmek için <code>check_prerequisites.sh</code> script'ini kullanabilirsiniz:
</p>
<pre>
# Script'i çalıştırılabilir yapın
chmod +x scripts/check_prerequisites.sh

# Tüm ön gereksinimleri kontrol edin
./scripts/check_prerequisites.sh
</pre>
<p>
    Bu script şunları kontrol eder:
</p>
<ul>
    <li>İşletim sistemi (RHEL 9.4 veya uyumlu)</li>
    <li>Docker ve Docker Compose (24.0+ ve V2 plugin)</li>
    <li>Bash, OpenSSL, Sudo, rsyslog</li>
    <li>Python 3.9+ ve cryptography paketi (opsiyonel ama önerilir)</li>
    <li>Donanım gereksinimleri (CPU, RAM, Disk)</li>
    <li>Port kullanılabilirliği</li>
</ul>

<h4>5.1.2 Manuel Sistem Gereksinimleri Kontrolü</h4>
<pre>
# CPU kontrolü (minimum 4 core)
nproc

# RAM kontrolü (minimum 8GB)
free -h

# Disk alanı kontrolü (minimum 50GB boş)
df -h

# Network bağlantısı kontrolü
ping -c 3 8.8.8.8
</pre>

<h4>5.1.2 Docker Kontrolleri</h4>
<pre>
# Docker versiyonu (24.0+)
docker --version

# Docker Compose versiyonu (V2)
docker compose version

# Docker servisi durumu
sudo systemctl status docker

# Docker test
sudo docker run hello-world
</pre>

<h4>5.1.3 Port Kontrolleri</h4>
<pre>
# Port 80 kontrolü
sudo netstat -tuln | grep :80
# veya
sudo ss -tuln | grep :80

# Port 443 kontrolü
sudo netstat -tuln | grep :443
# veya
sudo ss -tuln | grep :443

# Eğer portlar kullanılıyorsa, ilgili servisleri durdurun
</pre>

<h3>5.2 Uygulama Dosyalarını İndirme</h3>
<p>
    Uygulama dosyalarını sunucuya aktarın:
</p>

<h4>5.2.1 Dosya Yapısı</h4>
<p>
    Uygulama dosyaları aşağıdaki yapıda olmalıdır:
</p>
<pre>
app_directory/
├── docker-compose.yml
├── .env.example
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── alembic.ini
│   ├── app/
│   ├── migrations/
│   └── scripts/
├── frontend/
│   ├── Dockerfile
│   ├── package.json
│   └── src/
└── docker/
    ├── nginx/
    └── prometheus-vmware/
</pre>

<h4>5.2.2 Dosya Aktarımı</h4>
<p>
    Dosyaları SCP, SFTP veya başka bir yöntemle sunucuya aktarın:
</p>
<pre>
# SCP ile aktarım örneği
scp -r /local/path/to/app_directory root@server-ip:app_directory

# veya SFTP ile
sftp root@server-ip
put -r /local/path/to/app_directory app_directory
</pre>

<h3>5.3 Kurulum Script'i Çalıştırma</h3>
<p>
    Uygulama, kurulum script'i ile otomatik olarak yapılandırılır. 
    Script, kurulum sürecini adım adım yönetir ve gerekli tüm yapılandırmaları otomatik olarak yapar.
</p>

<h4>5.3.1 Kurulum Script'i Çalıştırma</h4>
<pre>
# Kurulum dizinine git
cd app_directory

# Kurulum script'ini çalıştırılabilir yap
chmod +x scripts/install.sh

# Kurulum script'ini çalıştır
sudo ./scripts/install.sh
</pre>

<h4>5.3.2 Dil Seçimi</h4>
<p>
    Script başladığında önce dil seçimi yapılır:
</p>
<ul>
    <li><strong>1) English (EN)</strong> - İngilizce</li>
    <li><strong>2) Türkçe (TR)</strong> - Türkçe</li>
</ul>
<p>
    Varsayılan dil İngilizce'dir.
</p>

<h4>5.3.3 Kullanıcı Girdileri</h4>
<p>
    Script sırasında aşağıdaki bilgiler istenir:
</p>
<ul>
    <li><strong>APP_BASE_DIR:</strong> Uygulama temel dizini (varsayılan: script'in bulunduğu dizin)</li>
    <li><strong>APP_NAME:</strong> Uygulama adı (varsayılan: DataCop Enterprise Platform)</li>
    <li><strong>APP_DOMAIN:</strong> Uygulama domain'i (FQDN). Boş bırakılırsa sistem hostname'i otomatik algılanır</li>
    <li><strong>ROOT_PASSWORD:</strong> Root kullanıcı şifresi (varsayılan: root123)</li>
</ul>

<h4>5.3.4 Otomatik İşlemler</h4>
<p>
    Script aşağıdaki işlemleri otomatik olarak yapar:
</p>
<ol>
    <li><strong>Şifre ve Key Oluşturma:</strong>
        <ul>
            <li>Database şifreleri (PostgreSQL, Grafana, Grafana VMware)</li>
            <li>Güvenlik key'leri (SECRET_KEY, INTERNAL_API_TOKEN, MASTER_ENCRYPTION_KEY)</li>
            <li>Encryption key (Fernet key)</li>
            <li>Grafana admin şifresi</li>
            <li>Redis şifresi</li>
            <li>OWASP ZAP API key</li>
        </ul>
    </li>
    <li><strong>Dizin Yapısı Oluşturma:</strong>
        <ul>
            <li>backend/certs</li>
            <li>docker/nginx/ssl</li>
            <li>keytabs</li>
            <li>backup</li>
            <li>docker/prometheus/sd</li>
        </ul>
    </li>
    <li><strong>Self-Signed SSL Sertifikası Oluşturma:</strong>
        <ul>
            <li>Eğer APP_DOMAIN veya sistem hostname'i mevcutsa, otomatik olarak self-signed sertifika oluşturulur</li>
            <li>Sertifika wildcard domain desteği ile oluşturulur (örn: *.domain.local)</li>
            <li>Sertifika ve private key <code>docker/nginx/ssl/</code> dizinine kaydedilir</li>
        </ul>
    </li>
    <li><strong>.env Dosyası Oluşturma:</strong>
        <ul>
            <li>Tüm environment variable'lar otomatik oluşturulur</li>
            <li>Şifreler ve key'ler güvenli şekilde .env dosyasına yazılır</li>
            <li>.env dosyası izinleri 600 (rw-------) olarak ayarlanır</li>
        </ul>
    </li>
    <li><strong>Syslog/rsyslog Yapılandırması:</strong>
        <ul>
            <li>Log dizini oluşturulur: <code>/var/log/$app_name_normalized/</code></li>
            <li>Audit log dosyası oluşturulur: <code>/var/log/$app_name_normalized/audit.log</code></li>
            <li>rsyslog konfigürasyonu oluşturulur: <code>/etc/rsyslog.d/50-datacop.conf</code></li>
            <li>rsyslog servisi yeniden yüklenir</li>
        </ul>
    </li>
    <li><strong>Dosya İzinleri Ayarlama:</strong>
        <ul>
            <li>.env dosyası: 600 (rw-------)</li>
            <li>SSL sertifikaları: uygun izinler</li>
        </ul>
    </li>
</ol>

<div class="note">
    <strong>Not:</strong> Script, mevcut ortamı temizler (varsa eski container'lar ve volume'ler). 
    Bu işlem güvenli bir şekilde yapılır ve sadece mevcut kurulum varsa çalışır.
</div>

<h3>5.4 Container'ları Başlatma</h3>
<p>
    Kurulum script'i tamamlandıktan sonra container'ları başlatın:
</p>

<h4>5.4.1 İlk Başlatma</h4>
<p>
    Script, self-signed sertifika oluşturulduysa tüm container'ları (Nginx dahil) başlatabilirsiniz:
</p>
<pre>
# Tüm container'ları başlat (Nginx dahil, sertifika mevcutsa)
cd app_directory
docker compose up -d --build
</pre>

<p>
    Eğer sertifika oluşturulmadıysa (domain/hostname yoksa), Nginx hariç başlatın:
</p>
<pre>
# Tüm container'ları başlat (Nginx hariç)
cd app_directory
docker compose up -d --build --scale nginx=0
</pre>

<div class="note">
    <strong>Not:</strong> Script otomatik olarak self-signed sertifika oluşturmaya çalışır. 
    Eğer domain veya hostname mevcutsa, sertifika otomatik oluşturulur ve tüm container'lar birlikte başlatılabilir. 
    Sertifika oluşturulamadıysa, HTTP üzerinden (port 3000 veya 8000) erişip UI'dan sertifika oluşturabilirsiniz.
</div>

<h4>5.4.2 Container Durumunu Kontrol Etme</h4>
<pre>
# Tüm container'ların durumunu kontrol et
docker compose ps

# Container loglarını kontrol et
docker compose logs -f

# Belirli bir container'ın loglarını kontrol et
docker compose logs -f fastapi-backend
</pre>

<h3>5.5 İlk Giriş</h3>
<p>
    Uygulama kurulumu tamamlandıktan sonra:
</p>
<ol>
    <li>Tarayıcıda uygulama URL'sine gidin:
        <ul>
            <li><strong>HTTPS:</strong> https://appname.domain.local (sertifika oluşturulduysa)</li>
            <li><strong>HTTP:</strong> http://server-ip:3000 (frontend) veya http://server-ip:8000 (backend API) (sertifika yoksa)</li>
        </ul>
    </li>
    <li>Root kullanıcı ile giriş yapın (kurulum script'inde belirlediğiniz şifre ile)</li>
    <li>İlk girişte root şifresini değiştirmeniz önerilir (Settings → Profile)</li>
    <li>vCenter ve AD yapılandırmasını yapın</li>
</ol>

<div class="note">
    <strong>Not:</strong> Self-signed sertifika kullanılıyorsa, tarayıcılar güvenlik uyarısı gösterecektir. 
    Bu normaldir ve "Advanced" → "Proceed to site" ile devam edebilirsiniz. 
    Production ortamında CA-signed sertifika kullanmanız önerilir.
</div>

<h3>5.6 Kurulum Sonrası Kontroller</h3>
<p>
    Kurulum sonrası aşağıdaki kontrolleri yapın:
</p>

<h4>5.6.1 Container Kontrolleri</h4>
<pre>
# Tüm container'ların çalıştığını kontrol et
docker compose ps

# Her container'ın "Up" durumunda olduğunu doğrulayın
</pre>

<h4>5.6.2 Servis Kontrolleri</h4>
<pre>
# Backend API erişilebilirliği
curl -k https://localhost/api/v1/health

# Frontend erişilebilirliği
curl -k https://localhost/

# Nginx durumu
docker compose logs nginx | tail -20
</pre>

<h4>5.6.3 Database Kontrolleri</h4>
<pre>
# PostgreSQL container'larının çalıştığını kontrol et
docker compose ps | grep postgres

# Database bağlantısını test et (backend container içinden)
docker compose exec fastapi-backend python -c "from app.core.database import engine; engine.connect(); print('OK')"
</pre>

<h3>5.7 Production Sertifikası (Opsiyonel)</h3>
<p>
    Self-signed sertifika yerine CA-signed sertifika kullanmak istiyorsanız:
</p>
<ol>
    <li>Uygulamaya root kullanıcı ile giriş yapın</li>
    <li>Settings → General → Nginx SSL Certificates sayfasına gidin</li>
    <li>"Generate CSR" butonuna tıklayın</li>
    <li>Domain ve SAN bilgilerini girin</li>
    <li>CSR'ı indirin ve CA'ya gönderin</li>
    <li>CA'dan gelen sertifikayı yükleyin</li>
    <li>Nginx container'ını yeniden başlatın: <code>docker compose restart nginx</code></li>
</ol>

<h2>6. vCenter Yönetimi</h2>

<h3>6.1 vCenter Ekleme</h3>
<p>
    <strong>Konum:</strong> Admin Panel → vCenter Management
</p>
<ol>
    <li><strong>vCenter Bilgileri:</strong>
        <ul>
            <li>Environment Name: vCenter'ın tanımlayıcı adı (örn: VCENTER01)</li>
            <li>vCenter Name: vCenter'ın görünen adı</li>
            <li>Hostname: vCenter server hostname veya IP adresi</li>
            <li>Port: vCenter API portu (varsayılan: 443)</li>
            <li>Username: vCenter kullanıcı adı</li>
            <li>Password: vCenter şifresi</li>
            <li>ISO Path: ISO dosyalarının datastore path'i (opsiyonel)</li>
        </ul>
    </li>
    <li><strong>Bağlantı Testi:</strong> vCenter eklemeden önce "Test Connection" butonu ile bağlantıyı test edin</li>
    <li><strong>Kaydetme:</strong> Bilgileri girdikten sonra "Save" butonuna tıklayın</li>
</ol>

<h3>6.2 vCenter Kullanıcı Yetkileri</h3>
<p>
    vCenter'da kullanılan kullanıcı hesabının aşağıdaki yetkilere sahip olması gerekir:
</p>
<ul>
    <li><strong>Read:</strong> VM listesi, VM bilgileri, vCenter yapılandırması</li>
    <li><strong>VirtualMachine.Config:</strong> VM yapılandırma değişiklikleri (ISO mount, snapshot)</li>
    <li><strong>VirtualMachine.Interact:</strong> VM güç yönetimi (Power On/Off/Restart/Suspend)</li>
    <li><strong>VirtualMachine.State:</strong> VM durum değişiklikleri</li>
    <li><strong>VirtualMachine.Snapshot:</strong> Snapshot oluşturma ve silme</li>
    <li><strong>Datastore.Browse:</strong> Datastore içeriğini görüntüleme (ISO listesi için)</li>
    <li><strong>Datastore.FileManagement:</strong> ISO dosyası yükleme (opsiyonel)</li>
</ul>

<div class="note">
    <strong>Not:</strong> Minimum yetkiler için "Read-only" rolü yeterli değildir. 
    VM yönetimi için yukarıdaki yetkilere sahip özel bir rol oluşturulmalıdır.
</div>

<h3>6.3 vCenter İşlemleri</h3>
<ul>
    <li><strong>VM Senkronizasyonu:</strong> "Sync VMs" butonu ile vCenter'dan VM'ler çekilir</li>
    <li><strong>Bağlantı Testi:</strong> "Test Connection" butonu ile vCenter bağlantısı test edilir</li>
    <li><strong>Düzenleme:</strong> vCenter bilgileri düzenlenebilir (şifre değişikliği dahil)</li>
    <li><strong>Silme:</strong> vCenter silinebilir (ilişkili VM'ler de silinir)</li>
    <li><strong>Sertifika Yönetimi:</strong> vCenter CA sertifikası yüklenebilir (SSL doğrulama için)</li>
</ul>

<h2>7. VM Listesi Yönetimi</h2>

<h3>7.1 Admin Panel - VM Listesi</h3>
<p>
    <strong>Konum:</strong> Admin Panel → VM List
</p>
<p>
    Admin kullanıcıları tüm vCenter'lardaki tüm VM'leri görüntüleyebilir ve yönetebilir.
</p>

<h4>7.1.1 VM İşlemleri</h4>
<ul>
    <li><strong>Güç Yönetimi:</strong>
        <ul>
            <li>Power On: VM'yi açma</li>
            <li>Power Off: VM'yi kapatma</li>
            <li>Restart: VM'yi yeniden başlatma</li>
            <li>Suspend: VM'yi askıya alma</li>
        </ul>
    </li>
    <li><strong>Snapshot İşlemleri:</strong>
        <ul>
            <li>Snapshot Oluşturma: VM'nin anlık görüntüsünü alma</li>
            <li>Snapshot Listesi: Mevcut snapshot'ları görüntüleme</li>
            <li>Snapshot Silme: Snapshot'ları silme</li>
        </ul>
    </li>
    <li><strong>ISO İşlemleri:</strong>
        <ul>
            <li>ISO Mount: ISO dosyasını VM'ye bağlama</li>
            <li>ISO Disconnect: ISO bağlantısını kesme</li>
            <li>ISO Upload: Yeni ISO dosyası yükleme</li>
            <li>Mevcut ISO Listesi: Datastore'daki ISO'ları görüntüleme</li>
        </ul>
    </li>
    <li><strong>Console Erişimi:</strong>
        <ul>
            <li>VMRC: VMware Remote Console (desktop client)</li>
            <li>HTML5: Web tabanlı console (browser)</li>
            <li>Text Console: SSH console (WebSocket)</li>
        </ul>
    </li>
    <li><strong>VM Detayları:</strong> VM özet bilgileri, hardware, snapshots, performans metrikleri</li>
    <li><strong>VM Refresh:</strong> Tek bir VM'nin bilgilerini vCenter'dan yenileme</li>
</ul>

<h3>7.2 Customer Panel - VM Listesi</h3>
<p>
    <strong>Konum:</strong> Customer Panel → VM List
</p>
<p>
    Customer kullanıcıları sadece kendilerine yetki verilmiş VM'leri görüntüleyebilir. 
    Yetkilendirme IAM modülü üzerinden yapılır (Host Targets ve Host Permissions).
</p>

<h4>7.2.1 Yetkilendirme</h4>
<ul>
    <li><strong>Host Targets:</strong> Kullanıcıya atanan host target'lar (VMware tag'leri)</li>
    <li><strong>Host Permissions:</strong>
        <ul>
            <li>Console Permission: Console erişim yetkisi</li>
            <li>Power Permission: Güç yönetimi yetkisi</li>
            <li>ISO Permission: ISO mount/disconnect yetkisi</li>
            <li>Snapshot Permission: Snapshot oluşturma/silme yetkisi</li>
        </ul>
    </li>
</ul>

<h4>7.2.2 Filtreleme</h4>
<ul>
    <li><strong>Power State Filtresi:</strong> "Tümü göster" checkbox'ı ile tüm VM'ler veya sadece açık VM'ler gösterilir</li>
    <li><strong>Arama:</strong> VM adı, IP adresi, vCenter adı ile arama yapılabilir</li>
    <li><strong>Sıralama:</strong> Kolon başlıklarına tıklayarak sıralama yapılabilir</li>
</ul>

<h2>8. VM Performans İzleme</h2>

<h3>8.1 VM Performance Sayfası</h3>
<p>
    <strong>Konum:</strong> Admin Panel → VM Performance
</p>
<p>
    Bu sayfa, tüm VM'lerin performans metriklerini Grafana dashboard'u üzerinden gösterir.
</p>

<h4>8.1.1 Çalışma Mantığı</h4>
<ul>
    <li>VMware vSphere Overview Dashboard kullanılır</li>
    <li>Prometheus-vmware'dan metrikler çekilir</li>
    <li>Grafana iframe içinde gösterilir</li>
    <li>Dark theme ve refresh interval ayarlanabilir</li>
</ul>

<h4>8.1.2 Dashboard Özellikleri</h4>
<ul>
    <li>CPU, Memory, Network metrikleri</li>
    <li>Datacenter, Host, VM, Datastore filtreleme</li>
    <li>Real-time güncelleme</li>
    <li>Fullscreen mod</li>
</ul>

<h2>9. VM Monitoring</h2>

<h3>9.1 VM Monitoring Sayfası</h3>
<p>
    <strong>Konum:</strong> Customer Panel → VM Monitoring
</p>
<p>
    Bu sayfa, yetkili VM'lerin performans grafiklerini gösterir.
</p>

<h4>9.1.1 Çalışma Mantığı</h4>
<ul>
    <li>Sadece yetkili VM'ler gösterilir (IAM ile filtreli)</li>
    <li>Prometheus-vmware'dan metrikler çekilir</li>
    <li>Plotly grafikleri kullanılır</li>
    <li>CPU, Memory, Network metrikleri gösterilir</li>
</ul>

<h4>9.1.2 Özellikler</h4>
<ul>
    <li>Çoklu VM seçimi ve karşılaştırma</li>
    <li>Metrik filtreleme (CPU, Memory, Network)</li>
    <li>Zaman aralığı seçimi</li>
    <li>Fullscreen mod</li>
    <li>Real-time güncelleme</li>
</ul>

<h2>10. IAM Modülü</h2>

<h3>10.1 IAM Modülü Nedir?</h3>
<p>
    IAM (Identity and Access Management) modülü, kullanıcı ve grup yönetimi, yetkilendirme 
    ve Active Directory entegrasyonu için kullanılır.
</p>
<p>
    <strong>Konum:</strong> Admin Panel → IAM Module
</p>

<h3>10.2 Kullanıcı Türleri</h3>
<ul>
    <li><strong>AD Users:</strong> Active Directory'den senkronize edilen kullanıcılar</li>
    <li><strong>Local Users:</strong> Uygulama içinde oluşturulan yerel kullanıcılar</li>
    <li><strong>Root User:</strong> Sistem yöneticisi (varsayılan: root)</li>
</ul>

<h3>10.3 Roller</h3>
<ul>
    <li><strong>Admin:</strong> Tüm yetkilere sahip, tüm VM'leri görebilir ve yönetebilir</li>
    <li><strong>Customer:</strong> Sadece yetkili VM'leri görebilir, yetkileri IAM ile belirlenir</li>
    <li><strong>None:</strong> Hiçbir yetkiye sahip değil</li>
</ul>

<h3>10.4 Tab'lar ve Kullanımları</h3>

<h4>10.4.1 Users Tab</h4>
<ul>
    <li><strong>Amaç:</strong> Kullanıcı listesi, rol atama, host target atama, host permissions yönetimi</li>
    <li><strong>İşlemler:</strong>
        <ul>
            <li>Kullanıcı listesi görüntüleme (AD ve Local kullanıcılar birleştirilmiş)</li>
            <li>Rol atama (Admin, Customer, None)</li>
            <li>Host Target atama (VMware tag'leri)</li>
            <li>Host Permissions yönetimi (Console, Power, ISO, Snapshot)</li>
            <li>Local kullanıcı ekleme/düzenleme/silme</li>
            <li>Kullanıcı yetkilerini görüntüleme (VM bazlı)</li>
        </ul>
    </li>
</ul>

<h4>8.4.2 Groups Tab</h4>
<ul>
    <li><strong>Amaç:</strong> AD grup listesi, grup rol atama, grup host target atama</li>
    <li><strong>İşlemler:</strong>
        <ul>
            <li>Grup listesi görüntüleme</li>
            <li>Grup rol atama</li>
            <li>Grup host target atama</li>
            <li>Grup host permissions yönetimi</li>
            <li>Grup üyelerini görüntüleme</li>
        </ul>
    </li>
</ul>

<h4>8.4.3 User MFA Management Tab</h4>
<ul>
    <li><strong>Amaç:</strong> Kullanıcıların MFA durumunu görüntüleme ve yönetme</li>
    <li><strong>İşlemler:</strong>
        <ul>
            <li>MFA durumu görüntüleme (Active, Not Setup)</li>
            <li>MFA reset (kullanıcının MFA'sını sıfırlama)</li>
            <li>Son doğrulama tarihini görüntüleme</li>
        </ul>
    </li>
</ul>

<h3>10.5 AD Konfigürasyonu</h3>

<h4>10.5.1 AD Config Ekleme</h4>
<ol>
    <li>IAM Module sayfasında "Add Config" butonuna tıklayın</li>
    <li>Aşağıdaki bilgileri girin:
        <ul>
            <li>Domain: AD domain adı (örn: domain.local)</li>
            <li>Server: AD server hostname veya IP</li>
            <li>Port: LDAP portu (389 veya 636)</li>
            <li>Base DN: AD base distinguished name (örn: DC=domain,DC=local)</li>
            <li>Bind Username: AD bind kullanıcı adı</li>
            <li>Bind Password: AD bind şifresi</li>
            <li>Use SSL: SSL kullanımı (port 636 için)</li>
        </ul>
    </li>
    <li>"Test Connection" ile bağlantıyı test edin</li>
    <li>"Save" ile kaydedin</li>
</ol>

<h4>10.5.2 AD Senkronizasyonu</h4>
<ul>
    <li><strong>Sync All:</strong> Tüm gruplar ve kullanıcılar senkronize edilir</li>
    <li><strong>Sync Users:</strong> Sadece kullanıcılar senkronize edilir</li>
    <li><strong>Sync Groups:</strong> Sadece gruplar senkronize edilir</li>
</ul>

<h3>10.6 AD Bind Kullanıcı Yetkileri</h3>
<p>
    AD senkronizasyonu için kullanılan bind kullanıcısının aşağıdaki yetkilere sahip olması gerekir:
</p>
<ul>
    <li><strong>Read:</strong> Kullanıcı ve grup bilgilerini okuma</li>
    <li><strong>Directory Services:</strong> AD yapısını okuma</li>
</ul>

<div class="note">
    <strong>Not:</strong> Minimum yetkiler için "Domain Users" grubu yeterli değildir. 
    "Domain Admins" grubu veya özel bir "Read-only" rolü oluşturulmalıdır.
</div>

<h2>11. Güvenlik Ayarları</h2>

<h3>11.1 Security Settings Sayfası</h3>
<p>
    <strong>Konum:</strong> Admin Panel → Settings → Security Settings
</p>
<p>
    Bu sayfa, güvenlik ile ilgili tüm ayarları içerir.
</p>

<h3>11.2 Tab'lar ve İşlemler</h3>

<h4>11.2.1 SSO Settings Tab</h4>
<ul>
    <li><strong>Kullanıcı:</strong> Root/Developer (düzenleme), Admin (görüntüleme)</li>
    <li><strong>İşlemler:</strong>
        <ul>
            <li>SSO aktif/pasif</li>
            <li>Kerberos Realm yapılandırması</li>
            <li>Service Principal Name (SPN) yapılandırması</li>
            <li>Keytab dosyası yükleme</li>
            <li>SSO test</li>
        </ul>
    </li>
</ul>

<h4>11.2.2 MFA Settings Tab</h4>
<ul>
    <li><strong>Kullanıcı:</strong> Root/Developer (düzenleme), Admin (görüntüleme)</li>
    <li><strong>İşlemler:</strong>
        <ul>
            <li>MFA aktif/pasif</li>
            <li>Remember days (MFA hatırlama süresi)</li>
            <li>Issuer name (QR code'da görünen isim)</li>
        </ul>
    </li>
</ul>

<h4>11.2.3 Security Config Tab</h4>
<ul>
    <li><strong>Kullanıcı:</strong> Root/Developer (düzenleme), Admin (görüntüleme)</li>
    <li><strong>İşlemler:</strong>
        <ul>
            <li>Token expiration süresi</li>
            <li>Active sessions görüntüleme</li>
            <li>Session invalidate (kullanıcı oturumunu sonlandırma)</li>
        </ul>
    </li>
</ul>

<h4>11.2.4 Certificates Tab</h4>
<ul>
    <li><strong>Kullanıcı:</strong> Root/Developer (düzenleme), Admin (görüntüleme)</li>
    <li><strong>İşlemler:</strong>
        <ul>
            <li>AD CA sertifikası yükleme/görüntüleme/silme</li>
            <li>vCenter CA sertifikası yükleme/görüntüleme/silme</li>
        </ul>
    </li>
</ul>

<h4>11.2.5 Nginx SSL Tab</h4>
<ul>
    <li><strong>Kullanıcı:</strong> Root/Developer (düzenleme), Admin (görüntüleme)</li>
    <li><strong>İşlemler:</strong>
        <ul>
            <li>Self-signed sertifika oluşturma (test için)</li>
            <li>CSR oluşturma ve indirme (production için)</li>
            <li>Sertifika yükleme</li>
            <li>Sertifika görüntüleme/silme</li>
        </ul>
    </li>
</ul>

<h4>11.2.6 Email Settings Tab</h4>
<ul>
    <li><strong>Kullanıcı:</strong> Root (düzenleme), Admin (görüntüleme)</li>
    <li><strong>İşlemler:</strong>
        <ul>
            <li>SMTP server yapılandırması</li>
            <li>SMTP test</li>
            <li>SMTP aktif/pasif</li>
            <li>E-posta bildirim tercihleri (root only)</li>
        </ul>
    </li>
</ul>

<h2>12. Audit Logs</h2>

<h3>12.1 Audit Logs Sayfası</h3>
<p>
    <strong>Konum:</strong> Admin Panel → Audit Logs
</p>
<p>
    Bu sayfa, sistemde gerçekleştirilen tüm işlemlerin loglarını gösterir.
</p>

<h3>12.2 Çalışma Mantığı</h3>
<ul>
    <li><strong>Log Türleri:</strong>
        <ul>
            <li>Admin Audit Logs: Admin işlemleri (encrypted)</li>
            <li>Customer Audit Logs: Customer işlemleri (encrypted)</li>
            <li>Audit Logs: Genel işlemler</li>
        </ul>
    </li>
    <li><strong>Log Detayları:</strong>
        <ul>
            <li>User: İşlemi yapan kullanıcı</li>
            <li>Action: İşlem türü (create, update, delete, login, vb.)</li>
            <li>Resource Type: İşlem yapılan kaynak (VM, User, vCenter, vb.)</li>
            <li>Resource ID: Kaynak ID'si</li>
            <li>Details: İşlem detayları (JSON, encrypted)</li>
            <li>Created At: İşlem zamanı</li>
        </ul>
    </li>
    <li><strong>Syslog Entegrasyonu:</strong>
        <ul>
            <li>Audit loglar Unix socket üzerinden rsyslog'a gönderilir</li>
            <li>Log dosyası: <code>/var/log/$app_name/audit.log</code></li>
            <li>Syslog aktif/pasif yapılabilir (root only)</li>
        </ul>
    </li>
</ul>

<h3>12.3 Özellikler</h3>
<ul>
    <li>Arama (kullanıcı, action, resource type)</li>
    <li>Filtreleme (tarih aralığı, log türü)</li>
    <li>Sıralama (tarih, kullanıcı, action)</li>
    <li>Export (CSV, Excel, PDF, Word)</li>
    <li>Kolon genişlik ayarlama</li>
</ul>

<h2>13. Settings Sayfası</h2>

<h3>13.1 Settings Sayfası</h3>
<p>
    <strong>Konum:</strong> Admin Panel → Settings
</p>
<p>
    Bu sayfa, genel uygulama ayarlarını içerir.
</p>

<h3>13.2 Tab'lar ve İşlemler</h3>

<h4>13.2.1 Profile Tab</h4>
<ul>
    <li><strong>Kullanıcı Bilgileri:</strong> Username, email, role, user type</li>
    <li><strong>Host Targets:</strong> Kullanıcıya atanan host target'lar</li>
    <li><strong>Host Permissions:</strong> Console, Power, ISO, Snapshot yetkileri</li>
    <li><strong>Preferences:</strong>
        <ul>
            <li>Language: TR/EN</li>
            <li>Theme Mode: Light/Dark/System</li>
            <li>Items Per Page: Sayfalama boyutu</li>
        </ul>
    </li>
</ul>

<h4>13.2.2 General Tab</h4>
<ul>
    <li><strong>Root Password Change:</strong> Root kullanıcı şifresi değiştirme (root only)</li>
    <li><strong>Dashboard Refresh Interval:</strong> Dashboard otomatik yenileme süresi (dakika)</li>
    <li><strong>VM List Refresh Interval:</strong> VM listesi otomatik yenileme süresi (dakika)</li>
    <li><strong>ISO Upload Max Size:</strong> ISO yükleme maksimum boyutu (GB, 0.1-20)</li>
    <li><strong>Nginx SSL Certificates:</strong> SSL sertifika yönetimi (bakınız: Security Settings)</li>
</ul>

<h4>13.2.3 Encryption Keys Tab</h4>
<ul>
    <li><strong>Kullanıcı:</strong> Root/Developer (düzenleme), Admin (görüntüleme)</li>
    <li><strong>İşlemler:</strong>
        <ul>
            <li>Encryption key listesi görüntüleme</li>
            <li>Active key görüntüleme</li>
            <li>Yeni key oluşturma (root only)</li>
            <li>Key rotation (root only)</li>
            <li>Rotation settings (enable/disable, interval)</li>
        </ul>
    </li>
</ul>

<h4>13.2.4 Backup Tab</h4>
<ul>
    <li><strong>Kullanıcı:</strong> Root/Developer only</li>
    <li><strong>İşlemler:</strong>
        <ul>
            <li>Database listesi görüntüleme</li>
            <li>Database export (CSV, SQL)</li>
            <li>Database import (asynchronous, progress tracking)</li>
            <li>Bulk operations (tüm database'ler)</li>
        </ul>
    </li>
</ul>

<h2>14. Ek Bilgiler</h2>

<h3>14.1 WebSocket Bağlantısı</h3>
<p>
    Uygulama, real-time bildirimler için WebSocket kullanır:
</p>
<ul>
    <li><strong>Endpoint:</strong> <code>/ws?token=JWT_TOKEN</code></li>
    <li><strong>Mesaj Türleri:</strong>
        <ul>
            <li>announcement_created, announcement_updated, announcement_deleted</li>
            <li>vm_updated, vm_power_state_changed</li>
            <li>host_targets_updated, host_permissions_updated</li>
            <li>heartbeat</li>
        </ul>
    </li>
</ul>

<h3>14.2 Celery Background Tasks</h3>
<p>
    Uygulama, arka planda çalışan görevler için Celery kullanır:
</p>
<ul>
    <li><strong>vCenter Sync:</strong> Her 5 dakikada bir VM senkronizasyonu</li>
    <li><strong>Dashboard Cache Refresh:</strong> Her 15 dakikada bir cache güncelleme</li>
    <li><strong>Disk Size Update:</strong> Günde 2 kez (07:00 ve 23:59) disk boyutu güncelleme</li>
    <li><strong>Encryption Key Rotation:</strong> Her gün 02:00'de key rotation kontrolü</li>
</ul>

<h3>14.3 Grafana Entegrasyonu</h3>
<ul>
    <li><strong>Prometheus-vmware:</strong> VMware exporter'dan VM metrikleri</li>
    <li><strong>Grafana Dashboards:</strong> VM Performance ve VM Monitoring sayfalarında kullanılır</li>
</ul>

<h2>15. Sorun Giderme</h2>

<h3>15.1 vCenter Bağlantı Sorunları</h3>
<ul>
    <li>vCenter hostname/IP erişilebilir mi? (ping, telnet 443)</li>
    <li>vCenter kullanıcı yetkileri yeterli mi?</li>
    <li>vCenter sertifikası yüklü mü? (SSL doğrulama için)</li>
    <li>Firewall kuralları doğru mu? (port 443 outbound)</li>
</ul>

<h3>15.2 AD Bağlantı Sorunları</h3>
<ul>
    <li>AD server erişilebilir mi? (ping, telnet 389/636)</li>
    <li>AD bind kullanıcı yetkileri yeterli mi?</li>
    <li>AD CA sertifikası yüklü mü? (SSL doğrulama için)</li>
    <li>Base DN doğru mu?</li>
    <li>Firewall kuralları doğru mu? (port 389/636 outbound)</li>
</ul>

<h3>15.3 VM İşlem Sorunları</h3>
<ul>
    <li>Kullanıcının host target'ı var mı?</li>
    <li>Kullanıcının ilgili permission'ı var mı? (console, power, iso, snapshot)</li>
    <li>VM durumu uygun mu? (örn: powered off VM'ye console bağlanamaz)</li>
    <li>vCenter bağlantısı aktif mi?</li>
</ul>

<h2>16. Destek ve Kaynaklar</h2>
<ul>
    <li>Uygulama dokümantasyonu: Help menüsünden erişilebilir</li>
    <li>SSO Setup Guide: Help menüsünden indirilebilir</li>
    <li>MFA Setup Guide: Help menüsünden indirilebilir</li>
    <li>Backend logları: <code>docker compose logs fastapi-backend</code></li>
    <li>Frontend logları: Browser console</li>
</ul>
"""
    
    def _get_general_setup_content_en(self) -> str:
        """English general setup guide content"""
        return """
<h2>1. About the Application</h2>
<p>
    This application is an enterprise platform designed for virtual machine (VM) management, 
    monitoring, and automation in VMware vCenter environments. The application provides 
    user management, authorization, security, and performance monitoring features.
</p>

<h3>1.1 Core Features</h3>
<ul>
    <li><strong>VM Management:</strong> VM listing, power management, snapshot operations, ISO mount/disconnect</li>
    <li><strong>vCenter Integration:</strong> Multi-vCenter support, automatic synchronization</li>
    <li><strong>IAM (Identity and Access Management):</strong> Active Directory integration, user/group management, role-based access control</li>
    <li><strong>Performance Monitoring:</strong> VM performance metrics, Grafana integration</li>
    <li><strong>Security:</strong> SSO (Single Sign-On), MFA (Multi-Factor Authentication), audit logging</li>
</ul>

<h2>2. System Requirements</h2>

<h3>2.1 Hardware Requirements</h3>
<table>
    <tr>
        <th>Criteria</th>
        <th>Minimum</th>
        <th>Recommended</th>
    </tr>
    <tr>
        <td>CPU</td>
        <td>4 cores</td>
        <td>8 cores+</td>
    </tr>
    <tr>
        <td>RAM</td>
        <td>8GB</td>
        <td>16GB+</td>
    </tr>
    <tr>
        <td>Disk Space</td>
        <td>50GB free</td>
        <td>100GB+ free</td>
    </tr>
    <tr>
        <td>Network</td>
        <td>1 Gbps (internal)</td>
        <td>1 Gbps+ (internal)</td>
    </tr>
</table>

<h3>2.2 Software Requirements</h3>
<ul>
    <li><strong>Operating System:</strong> RHEL 9.4 or compatible Linux distributions</li>
    <li><strong>Docker:</strong> 24.0+</li>
    <li><strong>Docker Compose:</strong> V2 plugin</li>
    <li><strong>OpenSSL:</strong> 1.1.1+ (for password/key generation, usually installed by default)</li>
    <li><strong>Python:</strong> 3.9+ (recommended, for ENCRYPTION_KEY generation, container uses 3.11+)</li>
    <li><strong>Node.js:</strong> 18+ (for frontend, inside container)</li>
</ul>

<h3>2.3 External Dependencies</h3>
<ul>
    <li><strong>VMware vCenter:</strong> vCenter Server access (optional, for VM management)</li>
    <li><strong>Active Directory:</strong> AD Server access (optional, for IAM)</li>
    <li><strong>SMTP Server:</strong> For email sending (optional)</li>
    <li><strong>DNS:</strong> Hostname resolution (recommended)</li>
</ul>

<h2>3. Port Requirements</h2>

<h3>3.1 External Ports</h3>
<table>
    <tr>
        <th>Port</th>
        <th>Service</th>
        <th>Source</th>
        <th>Destination</th>
        <th>Protocol</th>
        <th>Description</th>
    </tr>
    <tr>
        <td>80</td>
        <td>HTTP</td>
        <td>Client (Browser)</td>
        <td>Nginx Container</td>
        <td>TCP</td>
        <td>Redirect to HTTPS</td>
    </tr>
    <tr>
        <td>443</td>
        <td>HTTPS</td>
        <td>Client (Browser)</td>
        <td>Nginx Container</td>
        <td>TCP</td>
        <td>Main application access</td>
    </tr>
</table>

<h3>3.2 vCenter Connection Ports</h3>
<table>
    <tr>
        <th>Port</th>
        <th>Service</th>
        <th>Source</th>
        <th>Destination</th>
        <th>Protocol</th>
        <th>Description</th>
    </tr>
    <tr>
        <td>443</td>
        <td>vCenter API</td>
        <td>Backend Container</td>
        <td>vCenter Server</td>
        <td>TCP/HTTPS</td>
        <td>vCenter API connections (outbound)</td>
    </tr>
</table>

<h3>3.3 Active Directory Connection Ports</h3>
<table>
    <tr>
        <th>Port</th>
        <th>Service</th>
        <th>Source</th>
        <th>Destination</th>
        <th>Protocol</th>
        <th>Description</th>
    </tr>
    <tr>
        <td>389</td>
        <td>LDAP</td>
        <td>Backend Container</td>
        <td>AD Server</td>
        <td>TCP</td>
        <td>LDAP queries (outbound)</td>
    </tr>
    <tr>
        <td>636</td>
        <td>LDAPS</td>
        <td>Backend Container</td>
        <td>AD Server</td>
        <td>TCP/TLS</td>
        <td>Secure LDAP queries (outbound, if SSL is used)</td>
    </tr>
    <tr>
        <td>88</td>
        <td>Kerberos</td>
        <td>Backend Container</td>
        <td>AD Server (KDC)</td>
        <td>TCP/UDP</td>
        <td>Kerberos authentication (for SSO, outbound)</td>
    </tr>
    <tr>
        <td>464</td>
        <td>Kerberos Password</td>
        <td>Backend Container</td>
        <td>AD Server (KDC)</td>
        <td>TCP/UDP</td>
        <td>Kerberos password change (for SSO, outbound)</td>
    </tr>
</table>

<h3>3.4 SMTP Connection Ports</h3>
<table>
    <tr>
        <th>Port</th>
        <th>Service</th>
        <th>Source</th>
        <th>Destination</th>
        <th>Protocol</th>
        <th>Description</th>
    </tr>
    <tr>
        <td>25</td>
        <td>SMTP</td>
        <td>Backend Container</td>
        <td>SMTP Server</td>
        <td>TCP</td>
        <td>Email sending (outbound)</td>
    </tr>
    <tr>
        <td>587</td>
        <td>SMTP (TLS)</td>
        <td>Backend Container</td>
        <td>SMTP Server</td>
        <td>TCP/TLS</td>
        <td>Secure email sending (outbound, STARTTLS)</td>
    </tr>
    <tr>
        <td>465</td>
        <td>SMTP (SSL)</td>
        <td>Backend Container</td>
        <td>SMTP Server</td>
        <td>TCP/SSL</td>
        <td>Secure email sending (outbound, SSL)</td>
    </tr>
</table>

<h3>3.5 Internal Ports (Container Network)</h3>
<table>
    <tr>
        <th>Port</th>
        <th>Service</th>
        <th>Source</th>
        <th>Destination</th>
        <th>Protocol</th>
        <th>Description</th>
    </tr>
    <tr>
        <td>8000</td>
        <td>Backend API</td>
        <td>Nginx Container</td>
        <td>Backend Container</td>
        <td>TCP</td>
        <td>API requests (internal)</td>
    </tr>
    <tr>
        <td>3000</td>
        <td>Frontend</td>
        <td>Nginx Container</td>
        <td>Frontend Container</td>
        <td>TCP</td>
        <td>Frontend requests (internal)</td>
    </tr>
    <tr>
        <td>5432</td>
        <td>PostgreSQL (Auth)</td>
        <td>Backend Container</td>
        <td>PostgreSQL Container</td>
        <td>TCP</td>
        <td>Main database (internal)</td>
    </tr>
    <tr>
        <td>5433</td>
        <td>PostgreSQL (Grafana)</td>
        <td>Grafana Container</td>
        <td>PostgreSQL Container</td>
        <td>TCP</td>
        <td>Grafana database (internal)</td>
    </tr>
    <tr>
        <td>5434</td>
        <td>PostgreSQL (Grafana VMware)</td>
        <td>Grafana Container</td>
        <td>PostgreSQL Container</td>
        <td>TCP</td>
        <td>Grafana VMware database (internal)</td>
    </tr>
    <tr>
        <td>6379</td>
        <td>Redis</td>
        <td>Backend, Celery Containers</td>
        <td>Redis Container</td>
        <td>TCP</td>
        <td>Cache and queue (internal)</td>
    </tr>
    <tr>
        <td>9090</td>
        <td>Prometheus</td>
        <td>Grafana Container</td>
        <td>Prometheus Container</td>
        <td>TCP</td>
        <td>Metric queries (internal)</td>
    </tr>
    <tr>
        <td>9091</td>
        <td>Prometheus VMware</td>
        <td>Grafana Container</td>
        <td>Prometheus VMware Container</td>
        <td>TCP</td>
        <td>VMware metric queries (internal)</td>
    </tr>
</table>

<h2>4. Environment Preparation</h2>

<h3>4.1 Operating System Installation</h3>
<p>
    The application runs on RHEL 9.4 or compatible Linux distributions. 
    Follow these steps before installation:
</p>

<h4>4.1.1 Operating System Selection</h4>
<ul>
    <li><strong>Recommended:</strong> RHEL 9.4 or CentOS Stream 9</li>
    <li><strong>Alternative:</strong> Rocky Linux 9, AlmaLinux 9 or compatible distributions</li>
    <li><strong>Minimum:</strong> RHEL 9.0+ or compatible distributions</li>
</ul>

<h4>4.1.2 Operating System Installation</h4>
<ol>
    <li>Install RHEL 9.4 or compatible distribution on the server</li>
    <li>During installation, select the following package groups:
        <ul>
            <li>Base System → Base</li>
            <li>Base System → Network Tools</li>
            <li>Development → Development Tools (optional, for debugging)</li>
        </ul>
    </li>
    <li>Set and save root password</li>
    <li>Complete network configuration (IP, subnet, gateway, DNS)</li>
    <li>Set hostname (e.g., appname.domain.local)</li>
</ol>

<h3>4.2 Operating System Updates</h3>
<p>
    After installation, perform system updates:
</p>

<h4>4.2.1 RHEL/CentOS/Rocky Linux/AlmaLinux</h4>
<pre>
# Check for system updates
sudo dnf check-update

# Install all updates
sudo dnf update -y

# Reboot system (if needed)
sudo reboot
</pre>

<h4>4.2.2 Post-Update Checks</h4>
<ul>
    <li>Check kernel version: <code>uname -r</code></li>
    <li>Check system version: <code>cat /etc/os-release</code></li>
    <li>Test network connectivity: <code>ping 8.8.8.8</code></li>
    <li>Test DNS resolution: <code>nslookup google.com</code></li>
</ul>

<h3>4.3 Docker Installation</h3>
<p>
    The application uses Docker and Docker Compose. Docker installation is done with the following steps:
</p>

<h4>4.3.1 Adding Docker Repository (RHEL/CentOS/Rocky Linux/AlmaLinux)</h4>
<pre>
# Remove old Docker versions (if any)
sudo dnf remove -y docker docker-client docker-client-latest docker-common docker-latest docker-latest-logrotate docker-logrotate docker-engine

# Add Docker repository
sudo dnf config-manager --add-repo https://download.docker.com/linux/centos/docker-ce.repo

# Enable repository
sudo dnf config-manager --enable docker-ce-stable
</pre>

<h4>4.3.2 Docker Engine Installation</h4>
<pre>
# Install Docker Engine 24.0+
sudo dnf install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin

# Start Docker service
sudo systemctl start docker

# Enable Docker service for automatic startup
sudo systemctl enable docker

# Check Docker version
docker --version
</pre>

<div class="note">
    <strong>Note:</strong> Docker version must be 24.0 or higher. 
    If an older version is installed, update the repository and reinstall.
</div>

<h4>4.3.3 Docker Compose V2 Installation</h4>
<p>
    Docker Compose V2 is installed as a Docker Compose plugin along with Docker Engine. 
    Installation check:
</p>
<pre>
# Check Docker Compose version
docker compose version

# Output: Docker Compose version v2.x.x should be displayed
</pre>

<div class="note">
    <strong>Note:</strong> If <code>docker compose</code> command does not work, 
    reinstall the <code>docker-compose-plugin</code> package.
</div>

<h4>4.3.4 Docker Installation Verification</h4>
<pre>
# Check Docker service is running
sudo systemctl status docker

# Run Docker test container
sudo docker run hello-world

# Docker Compose test
docker compose version
</pre>

<h3>4.4 Additional Package Installation</h3>
<p>
    Additional packages required for application installation:
</p>

<h4>4.4.1 Basic Packages</h4>
<pre>
# Bash (usually installed by default)
bash --version

# OpenSSL (usually installed by default)
openssl version

# Python 3 (optional but recommended)
sudo dnf install -y python3 python3-pip
python3 --version
</pre>

<h4>4.4.2 rsyslog Installation (For Audit Logs)</h4>
<pre>
# Install rsyslog
sudo dnf install -y rsyslog

# Start rsyslog service
sudo systemctl start rsyslog

# Enable rsyslog service for automatic startup
sudo systemctl enable rsyslog

# Check rsyslog status
sudo systemctl status rsyslog
</pre>

<h3>4.5 Firewall Configuration</h3>
<p>
    Open required ports in the firewall for the application:
</p>

<h4>4.5.1 Firewall Service Check</h4>
<pre>
# Check firewall status
sudo systemctl status firewalld

# Start firewall if not active
sudo systemctl start firewalld
sudo systemctl enable firewalld
</pre>

<h4>4.5.2 Opening Ports</h4>
<pre>
# HTTP port (80)
sudo firewall-cmd --permanent --add-service=http
sudo firewall-cmd --permanent --add-port=80/tcp

# HTTPS port (443)
sudo firewall-cmd --permanent --add-service=https
sudo firewall-cmd --permanent --add-port=443/tcp

# Reload firewall rules
sudo firewall-cmd --reload

# Check open ports
sudo firewall-cmd --list-ports
sudo firewall-cmd --list-services
</pre>

<div class="note">
    <strong>Note:</strong> Internal ports (8000, 3000, 5432, etc.) do not need to be opened in the firewall. 
    These ports are only used within the container network.
</div>

<h3>4.6 SELinux Configuration (Optional)</h3>
<p>
    If SELinux is active, configure the necessary permissions for the application:
</p>
<pre>
# Check SELinux status
getenforce

# Set SELinux to permissive mode (for testing)
sudo setenforce 0

# Permanently set to permissive mode (optional)
sudo sed -i 's/SELINUX=enforcing/SELINUX=permissive/' /etc/selinux/config
</pre>

<div class="warning">
    <strong>Warning:</strong> In production environments, it is recommended to create necessary policies 
    instead of completely disabling SELinux.
</div>

<h2>5. Application Installation</h2>

<h3>5.1 Pre-Installation Checks</h3>
<p>
    Before starting the application installation, perform the following checks:
</p>

<h4>5.1.1 Automatic Prerequisites Check Script (Recommended)</h4>
<p>
    To automatically check all prerequisites, you can use the <code>check_prerequisites.sh</code> script:
</p>
<pre>
# Make the script executable
chmod +x scripts/check_prerequisites.sh

# Check all prerequisites
./scripts/check_prerequisites.sh
</pre>
<p>
    This script checks:
</p>
<ul>
    <li>Operating system (RHEL 9.4 or compatible)</li>
    <li>Docker and Docker Compose (24.0+ and V2 plugin)</li>
    <li>Bash, OpenSSL, Sudo, rsyslog</li>
    <li>Python 3.9+ and cryptography package (optional but recommended)</li>
    <li>Hardware requirements (CPU, RAM, Disk)</li>
    <li>Port availability</li>
</ul>

<h4>5.1.2 Manual System Requirements Check</h4>
<pre>
# CPU check (minimum 4 cores)
nproc

# RAM check (minimum 8GB)
free -h

# Disk space check (minimum 50GB free)
df -h

# Network connectivity check
ping -c 3 8.8.8.8
</pre>

<h4>5.1.2 Docker Checks</h4>
<pre>
# Docker version (24.0+)
docker --version

# Docker Compose version (V2)
docker compose version

# Docker service status
sudo systemctl status docker

# Docker test
sudo docker run hello-world
</pre>

<h4>5.1.3 Port Checks</h4>
<pre>
# Port 80 check
sudo netstat -tuln | grep :80
# or
sudo ss -tuln | grep :80

# Port 443 check
sudo netstat -tuln | grep :443
# or
sudo ss -tuln | grep :443

# If ports are in use, stop the relevant services
</pre>

<h3>5.2 Downloading Application Files</h3>
<p>
    Transfer application files to the server:
</p>

<h4>5.2.1 File Structure</h4>
<p>
    Application files should be in the following structure:
</p>
<pre>
app_directory/
├── docker-compose.yml
├── .env.example
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── alembic.ini
│   ├── app/
│   ├── migrations/
│   └── scripts/
├── frontend/
│   ├── Dockerfile
│   ├── package.json
│   └── src/
└── docker/
    ├── nginx/
    └── prometheus-vmware/
</pre>

<h4>5.2.2 File Transfer</h4>
<p>
    Transfer files to the server using SCP, SFTP or another method:
</p>
<pre>
# SCP transfer example
scp -r /local/path/to/app_directory root@server-ip:app_directory

# or using SFTP
sftp root@server-ip
put -r /local/path/to/app_directory app_directory
</pre>

<h3>5.3 Running Installation Script</h3>
<p>
    The application is configured automatically with the installation script. 
    The script manages the installation process step by step and automatically performs all necessary configurations.
</p>

<h4>5.3.1 Running Installation Script</h4>
<pre>
# Go to installation directory
cd app_directory

# Make installation script executable
chmod +x scripts/install.sh

# Run installation script
sudo ./scripts/install.sh
</pre>

<h4>5.3.2 Language Selection</h4>
<p>
    When the script starts, language selection is made first:
</p>
<ul>
    <li><strong>1) English (EN)</strong> - English</li>
    <li><strong>2) Türkçe (TR)</strong> - Turkish</li>
</ul>
<p>
    Default language is English.
</p>

<h4>5.3.3 User Inputs</h4>
<p>
    The following information is requested during the script:
</p>
<ul>
    <li><strong>APP_BASE_DIR:</strong> Application base directory (default: directory where script is located)</li>
    <li><strong>APP_NAME:</strong> Application name (default: DataCop Enterprise Platform)</li>
    <li><strong>APP_DOMAIN:</strong> Application domain (FQDN). If left empty, system hostname is auto-detected</li>
    <li><strong>ROOT_PASSWORD:</strong> Root user password (default: root123)</li>
</ul>

<h4>5.3.4 Automatic Operations</h4>
<p>
    The script automatically performs the following operations:
</p>
<ol>
    <li><strong>Password and Key Generation:</strong>
        <ul>
            <li>Database passwords (PostgreSQL, Grafana, Grafana VMware)</li>
            <li>Security keys (SECRET_KEY, INTERNAL_API_TOKEN, MASTER_ENCRYPTION_KEY)</li>
            <li>Encryption key (Fernet key)</li>
            <li>Grafana admin password</li>
            <li>Redis password</li>
            <li>OWASP ZAP API key</li>
        </ul>
    </li>
    <li><strong>Directory Structure Creation:</strong>
        <ul>
            <li>backend/certs</li>
            <li>docker/nginx/ssl</li>
            <li>keytabs</li>
            <li>backup</li>
            <li>docker/prometheus/sd</li>
        </ul>
    </li>
    <li><strong>Self-Signed SSL Certificate Generation:</strong>
        <ul>
            <li>If APP_DOMAIN or system hostname is available, self-signed certificate is automatically generated</li>
            <li>Certificate is created with wildcard domain support (e.g., *.domain.local)</li>
            <li>Certificate and private key are saved to <code>docker/nginx/ssl/</code> directory</li>
        </ul>
    </li>
    <li><strong>.env File Creation:</strong>
        <ul>
            <li>All environment variables are automatically created</li>
            <li>Passwords and keys are securely written to .env file</li>
            <li>.env file permissions are set to 600 (rw-------)</li>
        </ul>
    </li>
    <li><strong>Syslog/rsyslog Configuration:</strong>
        <ul>
            <li>Log directory is created: <code>/var/log/$app_name_normalized/</code></li>
            <li>Audit log file is created: <code>/var/log/$app_name_normalized/audit.log</code></li>
            <li>rsyslog configuration is created: <code>/etc/rsyslog.d/50-datacop.conf</code></li>
            <li>rsyslog service is reloaded</li>
        </ul>
    </li>
    <li><strong>File Permissions Setting:</strong>
        <ul>
            <li>.env file: 600 (rw-------)</li>
            <li>SSL certificates: appropriate permissions</li>
        </ul>
    </li>
</ol>

<div class="note">
    <strong>Note:</strong> The script cleans existing environment (if old containers and volumes exist). 
    This operation is performed safely and only runs if an existing installation is found.
</div>

<h3>5.4 Starting Containers</h3>
<p>
    After the installation script is completed, start the containers:
</p>

<h4>5.4.1 Initial Startup</h4>
<p>
    If the script generated a self-signed certificate, you can start all containers (including Nginx):
</p>
<pre>
# Start all containers (including Nginx, if certificate exists)
cd app_directory
docker compose up -d --build
</pre>

<p>
    If certificate was not generated (no domain/hostname), start without Nginx:
</p>
<pre>
# Start all containers (except Nginx)
cd app_directory
docker compose up -d --build --scale nginx=0
</pre>

<div class="note">
    <strong>Note:</strong> The script automatically attempts to generate a self-signed certificate. 
    If domain or hostname is available, certificate is automatically generated and all containers can be started together. 
    If certificate generation failed, you can access via HTTP (port 3000 or 8000) and create certificate from UI.
</div>

<h4>5.4.2 Checking Container Status</h4>
<pre>
# Check status of all containers
docker compose ps

# Check container logs
docker compose logs -f

# Check logs of a specific container
docker compose logs -f fastapi-backend
</pre>

<h3>5.5 First Login</h3>
<p>
    After application installation is complete:
</p>
<ol>
    <li>Navigate to application URL in browser:
        <ul>
            <li><strong>HTTPS:</strong> https://appname.domain.local (if certificate was generated)</li>
            <li><strong>HTTP:</strong> http://server-ip:3000 (frontend) or http://server-ip:8000 (backend API) (if no certificate)</li>
        </ul>
    </li>
    <li>Log in with root user (password set during installation script)</li>
    <li>It is recommended to change root password on first login (Settings → Profile)</li>
    <li>Configure vCenter and AD</li>
</ol>

<div class="note">
    <strong>Note:</strong> If using self-signed certificate, browsers will show a security warning. 
    This is normal and you can proceed by clicking "Advanced" → "Proceed to site". 
    It is recommended to use CA-signed certificate in production environments.
</div>

<h3>5.6 Post-Installation Checks</h3>
<p>
    After installation, perform the following checks:
</p>

<h4>5.6.1 Container Checks</h4>
<pre>
# Check all containers are running
docker compose ps

# Verify each container is in "Up" status
</pre>

<h4>5.6.2 Service Checks</h4>
<pre>
# Backend API accessibility
curl -k https://localhost/api/v1/health

# Frontend accessibility
curl -k https://localhost/

# Nginx status
docker compose logs nginx | tail -20
</pre>

<h4>5.6.3 Database Checks</h4>
<pre>
# Check PostgreSQL containers are running
docker compose ps | grep postgres

# Test database connection (from backend container)
docker compose exec fastapi-backend python -c "from app.core.database import engine; engine.connect(); print('OK')"
</pre>

<h3>5.7 Production Certificate (Optional)</h3>
<p>
    If you want to use CA-signed certificate instead of self-signed certificate:
</p>
<ol>
    <li>Log in to the application with root user</li>
    <li>Go to Settings → General → Nginx SSL Certificates page</li>
    <li>Click "Generate CSR" button</li>
    <li>Enter domain and SAN information</li>
    <li>Download CSR and send to CA</li>
    <li>Upload certificate received from CA</li>
    <li>Restart Nginx container: <code>docker compose restart nginx</code></li>
</ol>

<h2>6. vCenter Management</h2>

<h3>6.1 Adding vCenter</h3>
<p>
    <strong>Location:</strong> Admin Panel → vCenter Management
</p>
<ol>
    <li><strong>vCenter Information:</strong>
        <ul>
            <li>Environment Name: vCenter identifier name (e.g., VCENTER01)</li>
            <li>vCenter Name: vCenter display name</li>
            <li>Hostname: vCenter server hostname or IP address</li>
            <li>Port: vCenter API port (default: 443)</li>
            <li>Username: vCenter username</li>
            <li>Password: vCenter password</li>
            <li>ISO Path: Datastore path for ISO files (optional)</li>
        </ul>
    </li>
    <li><strong>Connection Test:</strong> Test connection before adding vCenter using "Test Connection" button</li>
    <li><strong>Saving:</strong> Click "Save" button after entering information</li>
</ol>

<h3>6.2 vCenter User Permissions</h3>
<p>
    The user account used in vCenter must have the following permissions:
</p>
<ul>
    <li><strong>Read:</strong> VM list, VM information, vCenter configuration</li>
    <li><strong>VirtualMachine.Config:</strong> VM configuration changes (ISO mount, snapshot)</li>
    <li><strong>VirtualMachine.Interact:</strong> VM power management (Power On/Off/Restart/Suspend)</li>
    <li><strong>VirtualMachine.State:</strong> VM state changes</li>
    <li><strong>VirtualMachine.Snapshot:</strong> Snapshot creation and deletion</li>
    <li><strong>Datastore.Browse:</strong> Browse datastore content (for ISO list)</li>
    <li><strong>Datastore.FileManagement:</strong> ISO file upload (optional)</li>
</ul>

<div class="note">
    <strong>Note:</strong> "Read-only" role is not sufficient for minimum permissions. 
    A custom role with the above permissions must be created for VM management.
</div>

<h3>6.3 vCenter Operations</h3>
<ul>
    <li><strong>VM Synchronization:</strong> VMs are pulled from vCenter using "Sync VMs" button</li>
    <li><strong>Connection Test:</strong> vCenter connection is tested using "Test Connection" button</li>
    <li><strong>Editing:</strong> vCenter information can be edited (including password change)</li>
    <li><strong>Deletion:</strong> vCenter can be deleted (associated VMs are also deleted)</li>
    <li><strong>Certificate Management:</strong> vCenter CA certificate can be uploaded (for SSL verification)</li>
</ul>

<h2>7. VM List Management</h2>

<h3>7.1 Admin Panel - VM List</h3>
<p>
    <strong>Location:</strong> Admin Panel → VM List
</p>
<p>
    Admin users can view and manage all VMs from all vCenters.
</p>

<h4>7.1.1 VM Operations</h4>
<ul>
    <li><strong>Power Management:</strong>
        <ul>
            <li>Power On: Turn on VM</li>
            <li>Power Off: Turn off VM</li>
            <li>Restart: Restart VM</li>
            <li>Suspend: Suspend VM</li>
        </ul>
    </li>
    <li><strong>Snapshot Operations:</strong>
        <ul>
            <li>Create Snapshot: Take VM snapshot</li>
            <li>Snapshot List: View existing snapshots</li>
            <li>Delete Snapshot: Delete snapshots</li>
        </ul>
    </li>
    <li><strong>ISO Operations:</strong>
        <ul>
            <li>ISO Mount: Mount ISO file to VM</li>
            <li>ISO Disconnect: Disconnect ISO</li>
            <li>ISO Upload: Upload new ISO file</li>
            <li>Existing ISO List: View ISOs in datastore</li>
        </ul>
    </li>
    <li><strong>Console Access:</strong>
        <ul>
            <li>VMRC: VMware Remote Console (desktop client)</li>
            <li>HTML5: Web-based console (browser)</li>
            <li>Text Console: SSH console (WebSocket)</li>
        </ul>
    </li>
    <li><strong>VM Details:</strong> VM summary information, hardware, snapshots, performance metrics</li>
    <li><strong>VM Refresh:</strong> Refresh single VM information from vCenter</li>
</ul>

<h3>7.2 Customer Panel - VM List</h3>
<p>
    <strong>Location:</strong> Customer Panel → VM List
</p>
<p>
    Customer users can only view and manage VMs they are authorized for. 
    Authorization is done through IAM module (Host Targets and Host Permissions).
</p>

<h4>7.2.1 Authorization</h4>
<ul>
    <li><strong>Host Targets:</strong> Host targets assigned to user (VMware tags)</li>
    <li><strong>Host Permissions:</strong>
        <ul>
            <li>Console Permission: Console access permission</li>
            <li>Power Permission: Power management permission</li>
            <li>ISO Permission: ISO mount/disconnect permission</li>
            <li>Snapshot Permission: Snapshot create/delete permission</li>
        </ul>
    </li>
</ul>

<h4>7.2.2 Filtering</h4>
<ul>
    <li><strong>Power State Filter:</strong> Show all VMs or only powered-on VMs using "Show All" checkbox</li>
    <li><strong>Search:</strong> Search by VM name, IP address, vCenter name</li>
    <li><strong>Sorting:</strong> Sort by clicking column headers</li>
</ul>

<h2>8. VM Performance Monitoring</h2>

<h3>8.1 VM Performance Page</h3>
<p>
    <strong>Location:</strong> Admin Panel → VM Performance
</p>
<p>
    This page displays performance metrics for all VMs through Grafana dashboard.
</p>

<h4>8.1.1 How It Works</h4>
<ul>
    <li>Uses VMware vSphere Overview Dashboard</li>
    <li>Fetches metrics from Prometheus-vmware</li>
    <li>Displays Grafana in iframe</li>
    <li>Dark theme and refresh interval can be configured</li>
</ul>

<h4>8.1.2 Dashboard Features</h4>
<ul>
    <li>CPU, Memory, Network metrics</li>
    <li>Datacenter, Host, VM, Datastore filtering</li>
    <li>Real-time updates</li>
    <li>Fullscreen mode</li>
</ul>

<h2>9. VM Monitoring</h2>

<h3>9.1 VM Monitoring Page</h3>
<p>
    <strong>Location:</strong> Customer Panel → VM Monitoring
</p>
<p>
    This page displays performance graphs for authorized VMs.
</p>

<h4>9.1.1 How It Works</h4>
<ul>
    <li>Only authorized VMs are shown (filtered by IAM)</li>
    <li>Fetches metrics from Prometheus-vmware</li>
    <li>Uses Plotly graphs</li>
    <li>Displays CPU, Memory, Network metrics</li>
</ul>

<h4>9.1.2 Features</h4>
<ul>
    <li>Multiple VM selection and comparison</li>
    <li>Metric filtering (CPU, Memory, Network)</li>
    <li>Time range selection</li>
    <li>Fullscreen mode</li>
    <li>Real-time updates</li>
</ul>

<h2>10. IAM Module</h2>

<h3>10.1 What is IAM Module?</h3>
<p>
    IAM (Identity and Access Management) module is used for user and group management, 
    authorization, and Active Directory integration.
</p>
<p>
    <strong>Location:</strong> Admin Panel → IAM Module
</p>

<h3>10.2 User Types</h3>
<ul>
    <li><strong>AD Users:</strong> Users synchronized from Active Directory</li>
    <li><strong>Local Users:</strong> Local users created within the application</li>
    <li><strong>Root User:</strong> System administrator (default: root)</li>
</ul>

<h3>10.3 Roles</h3>
<ul>
    <li><strong>Admin:</strong> Has all permissions, can view and manage all VMs</li>
    <li><strong>Customer:</strong> Can only view authorized VMs, permissions determined by IAM</li>
    <li><strong>None:</strong> Has no permissions</li>
</ul>

<h3>10.4 Tabs and Usage</h3>

<h4>10.4.1 Users Tab</h4>
<ul>
    <li><strong>Purpose:</strong> User list, role assignment, host target assignment, host permissions management</li>
    <li><strong>Operations:</strong>
        <ul>
            <li>View user list (AD and Local users combined)</li>
            <li>Role assignment (Admin, Customer, None)</li>
            <li>Host Target assignment (VMware tags)</li>
            <li>Host Permissions management (Console, Power, ISO, Snapshot)</li>
            <li>Add/edit/delete local users</li>
            <li>View user permissions (VM-based)</li>
        </ul>
    </li>
</ul>

<h4>10.4.2 Groups Tab</h4>
<ul>
    <li><strong>Purpose:</strong> AD group list, group role assignment, group host target assignment</li>
    <li><strong>Operations:</strong>
        <ul>
            <li>View group list</li>
            <li>Group role assignment</li>
            <li>Group host target assignment</li>
            <li>Group host permissions management</li>
            <li>View group members</li>
        </ul>
    </li>
</ul>

<h4>10.4.3 User MFA Management Tab</h4>
<ul>
    <li><strong>Purpose:</strong> View and manage user MFA status</li>
    <li><strong>Operations:</strong>
        <ul>
            <li>View MFA status (Active, Not Setup)</li>
            <li>MFA reset (reset user's MFA)</li>
            <li>View last verification date</li>
        </ul>
    </li>
</ul>

<h3>10.5 AD Configuration</h3>

<h4>10.5.1 Adding AD Config</h4>
<ol>
    <li>Click "Add Config" button on IAM Module page</li>
    <li>Enter the following information:
        <ul>
            <li>Domain: AD domain name (e.g., domain.local)</li>
            <li>Server: AD server hostname or IP</li>
            <li>Port: LDAP port (389 or 636)</li>
            <li>Base DN: AD base distinguished name (e.g., DC=domain,DC=local)</li>
            <li>Bind Username: AD bind username</li>
            <li>Bind Password: AD bind password</li>
            <li>Use SSL: SSL usage (for port 636)</li>
        </ul>
    </li>
    <li>Test connection using "Test Connection"</li>
    <li>Save using "Save"</li>
</ol>

<h4>10.5.2 AD Synchronization</h4>
<ul>
    <li><strong>Sync All:</strong> All groups and users are synchronized</li>
    <li><strong>Sync Users:</strong> Only users are synchronized</li>
    <li><strong>Sync Groups:</strong> Only groups are synchronized</li>
</ul>

<h3>10.6 AD Bind User Permissions</h3>
<p>
    The bind user used for AD synchronization must have the following permissions:
</p>
<ul>
    <li><strong>Read:</strong> Read user and group information</li>
    <li><strong>Directory Services:</strong> Read AD structure</li>
</ul>

<div class="note">
    <strong>Note:</strong> "Domain Users" group is not sufficient for minimum permissions. 
    "Domain Admins" group or a custom "Read-only" role must be created.
</div>

<h2>11. Security Settings</h2>

<h3>11.1 Security Settings Page</h3>
<p>
    <strong>Location:</strong> Admin Panel → Settings → Security Settings
</p>
<p>
    This page contains all security-related settings.
</p>

<h3>11.2 Tabs and Operations</h3>

<h4>11.2.1 SSO Settings Tab</h4>
<ul>
    <li><strong>User:</strong> Root/Developer (edit), Admin (view)</li>
    <li><strong>Operations:</strong>
        <ul>
            <li>SSO enable/disable</li>
            <li>Kerberos Realm configuration</li>
            <li>Service Principal Name (SPN) configuration</li>
            <li>Keytab file upload</li>
            <li>SSO test</li>
        </ul>
    </li>
</ul>

<h4>11.2.2 MFA Settings Tab</h4>
<ul>
    <li><strong>User:</strong> Root/Developer (edit), Admin (view)</li>
    <li><strong>Operations:</strong>
        <ul>
            <li>MFA enable/disable</li>
            <li>Remember days (MFA remember duration)</li>
            <li>Issuer name (name shown in QR code)</li>
        </ul>
    </li>
</ul>

<h4>11.2.3 Security Config Tab</h4>
<ul>
    <li><strong>User:</strong> Root/Developer (edit), Admin (view)</li>
    <li><strong>Operations:</strong>
        <ul>
            <li>Token expiration duration</li>
            <li>View active sessions</li>
            <li>Session invalidate (terminate user session)</li>
        </ul>
    </li>
</ul>

<h4>11.2.4 Certificates Tab</h4>
<ul>
    <li><strong>User:</strong> Root/Developer (edit), Admin (view)</li>
    <li><strong>Operations:</strong>
        <ul>
            <li>Upload/view/delete AD CA certificate</li>
            <li>Upload/view/delete vCenter CA certificate</li>
        </ul>
    </li>
</ul>

<h4>11.2.5 Nginx SSL Tab</h4>
<ul>
    <li><strong>User:</strong> Root/Developer (edit), Admin (view)</li>
    <li><strong>Operations:</strong>
        <ul>
            <li>Generate self-signed certificate (for testing)</li>
            <li>Generate and download CSR (for production)</li>
            <li>Upload certificate</li>
            <li>View/delete certificate</li>
        </ul>
    </li>
</ul>

<h4>11.2.6 Email Settings Tab</h4>
<ul>
    <li><strong>User:</strong> Root (edit), Admin (view)</li>
    <li><strong>Operations:</strong>
        <ul>
            <li>SMTP server configuration</li>
            <li>SMTP test</li>
            <li>SMTP enable/disable</li>
            <li>Email notification preferences (root only)</li>
        </ul>
    </li>
</ul>

<h2>12. Audit Logs</h2>

<h3>12.1 Audit Logs Page</h3>
<p>
    <strong>Location:</strong> Admin Panel → Audit Logs
</p>
<p>
    This page displays logs of all operations performed in the system.
</p>

<h3>12.2 How It Works</h3>
<ul>
    <li><strong>Log Types:</strong>
        <ul>
            <li>Admin Audit Logs: Admin operations (encrypted)</li>
            <li>Customer Audit Logs: Customer operations (encrypted)</li>
            <li>Audit Logs: General operations</li>
        </ul>
    </li>
    <li><strong>Log Details:</strong>
        <ul>
            <li>User: User who performed the operation</li>
            <li>Action: Operation type (create, update, delete, login, etc.)</li>
            <li>Resource Type: Resource on which operation was performed (VM, User, vCenter, etc.)</li>
            <li>Resource ID: Resource ID</li>
            <li>Details: Operation details (JSON, encrypted)</li>
            <li>Created At: Operation time</li>
        </ul>
    </li>
    <li><strong>Syslog Integration:</strong>
        <ul>
            <li>Audit logs are sent to rsyslog via Unix socket</li>
            <li>Log file: <code>/var/log/$app_name/audit.log</code></li>
            <li>Syslog can be enabled/disabled (root only)</li>
        </ul>
    </li>
</ul>

<h3>12.3 Features</h3>
<ul>
    <li>Search (user, action, resource type)</li>
    <li>Filtering (date range, log type)</li>
    <li>Sorting (date, user, action)</li>
    <li>Export (CSV, Excel, PDF, Word)</li>
    <li>Column width adjustment</li>
</ul>

<h2>13. Settings Page</h2>

<h3>13.1 Settings Page</h3>
<p>
    <strong>Location:</strong> Admin Panel → Settings
</p>
<p>
    This page contains general application settings.
</p>

<h3>13.2 Tabs and Operations</h3>

<h4>13.2.1 Profile Tab</h4>
<ul>
    <li><strong>User Information:</strong> Username, email, role, user type</li>
    <li><strong>Host Targets:</strong> Host targets assigned to user</li>
    <li><strong>Host Permissions:</strong> Console, Power, ISO, Snapshot permissions</li>
    <li><strong>Preferences:</strong>
        <ul>
            <li>Language: TR/EN</li>
            <li>Theme Mode: Light/Dark/System</li>
            <li>Items Per Page: Pagination size</li>
        </ul>
    </li>
</ul>

<h4>13.2.2 General Tab</h4>
<ul>
    <li><strong>Root Password Change:</strong> Change root user password (root only)</li>
    <li><strong>Dashboard Refresh Interval:</strong> Dashboard automatic refresh duration (minutes)</li>
    <li><strong>VM List Refresh Interval:</strong> VM list automatic refresh duration (minutes)</li>
    <li><strong>ISO Upload Max Size:</strong> ISO upload maximum size (GB, 0.1-20)</li>
    <li><strong>Nginx SSL Certificates:</strong> SSL certificate management (see: Security Settings)</li>
</ul>

<h4>13.2.3 Encryption Keys Tab</h4>
<ul>
    <li><strong>User:</strong> Root/Developer (edit), Admin (view)</li>
    <li><strong>Operations:</strong>
        <ul>
            <li>View encryption key list</li>
            <li>View active key</li>
            <li>Create new key (root only)</li>
            <li>Key rotation (root only)</li>
            <li>Rotation settings (enable/disable, interval)</li>
        </ul>
    </li>
</ul>

<h4>13.2.4 Backup Tab</h4>
<ul>
    <li><strong>User:</strong> Root/Developer only</li>
    <li><strong>Operations:</strong>
        <ul>
            <li>View database list</li>
            <li>Database export (CSV, SQL)</li>
            <li>Database import (asynchronous, progress tracking)</li>
            <li>Bulk operations (all databases)</li>
        </ul>
    </li>
</ul>

<h2>14. Additional Information</h2>

<h3>14.1 WebSocket Connection</h3>
<p>
    The application uses WebSocket for real-time notifications:
</p>
<ul>
    <li><strong>Endpoint:</strong> <code>/ws?token=JWT_TOKEN</code></li>
    <li><strong>Message Types:</strong>
        <ul>
            <li>announcement_created, announcement_updated, announcement_deleted</li>
            <li>vm_updated, vm_power_state_changed</li>
            <li>host_targets_updated, host_permissions_updated</li>
            <li>heartbeat</li>
        </ul>
    </li>
</ul>

<h3>14.2 Celery Background Tasks</h3>
<p>
    The application uses Celery for background tasks:
</p>
<ul>
    <li><strong>vCenter Sync:</strong> VM synchronization every 5 minutes</li>
    <li><strong>Dashboard Cache Refresh:</strong> Cache update every 15 minutes</li>
    <li><strong>Disk Size Update:</strong> Disk size update twice daily (07:00 and 23:59)</li>
    <li><strong>Encryption Key Rotation:</strong> Key rotation check daily at 02:00</li>
</ul>

<h3>14.3 Grafana Integration</h3>
<ul>
    <li><strong>Prometheus-vmware:</strong> VM metrics from VMware exporter</li>
    <li><strong>Grafana Dashboards:</strong> Used in VM Performance and VM Monitoring pages</li>
</ul>

<h2>15. Troubleshooting</h2>

<h3>15.1 vCenter Connection Issues</h3>
<ul>
    <li>Is vCenter hostname/IP accessible? (ping, telnet 443)</li>
    <li>Are vCenter user permissions sufficient?</li>
    <li>Is vCenter certificate uploaded? (for SSL verification)</li>
    <li>Are firewall rules correct? (port 443 outbound)</li>
</ul>

<h3>15.2 AD Connection Issues</h3>
<ul>
    <li>Is AD server accessible? (ping, telnet 389/636)</li>
    <li>Are AD bind user permissions sufficient?</li>
    <li>Is AD CA certificate uploaded? (for SSL verification)</li>
    <li>Is Base DN correct?</li>
    <li>Are firewall rules correct? (port 389/636 outbound)</li>
</ul>

<h3>15.3 VM Operation Issues</h3>
<ul>
    <li>Does user have host target?</li>
    <li>Does user have relevant permission? (console, power, iso, snapshot)</li>
    <li>Is VM state appropriate? (e.g., cannot connect console to powered off VM)</li>
    <li>Is vCenter connection active?</li>
</ul>

<h2>16. Support and Resources</h2>
<ul>
    <li>Application documentation: Accessible from Help menu</li>
    <li>SSO Setup Guide: Downloadable from Help menu</li>
    <li>MFA Setup Guide: Downloadable from Help menu</li>
    <li>Backend logs: <code>docker compose logs fastapi-backend</code></li>
    <li>Frontend logs: Browser console</li>
</ul>
"""

