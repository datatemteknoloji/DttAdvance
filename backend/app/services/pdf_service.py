"""
PDF Service
Generates PDF documentation for SSO and MFA setup using WeasyPrint
"""
import io
import os
from datetime import datetime
from typing import Optional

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
        <p class="date">DataCop Enterprise Platform - {datetime.now().strftime('%Y-%m-%d')}</p>
    </div>
    <div class="content">
        {content}
    </div>
    <div class="footer">
        <p>DataCop Enterprise Platform &copy; {datetime.now().year}</p>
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
setspn -A HTTP/datacop.domain.com DOMAIN\\svc-datacop

# SPN'in oluşturulduğunu doğrula
setspn -L DOMAIN\\svc-datacop
</pre>

<h4>Yöntem 2: ADSI Edit ile</h4>
<ol>
    <li>ADSI Edit'i açın</li>
    <li>Service account'u bulun</li>
    <li>Sağ tıklayın → Properties</li>
    <li><code>servicePrincipalName</code> özelliğini düzenleyin</li>
    <li><code>HTTP/datacop.domain.com</code> ekleyin</li>
</ol>

<div class="warning">
    <strong>Uyarı:</strong> SPN formatı çok önemlidir. Hostname ve domain adı tam olarak 
    eşleşmelidir. Örnek: <code>HTTP/datacop.sirket.local</code>
</div>

<h3>3.3 Keytab Dosyası Oluşturma</h3>
<p>Keytab dosyası, Linux sunucuda Kerberos kimlik doğrulaması için kullanılır.</p>

<h4>Windows Server'da ktpass Kullanarak</h4>
<ol>
    <li>Windows Server'da <strong>Remote Server Administration Tools (RSAT)</strong> yüklü olmalı</li>
    <li>Command Prompt'u <strong>Administrator</strong> olarak açın</li>
    <li>Aşağıdaki komutu çalıştırın:
<pre>
ktpass -princ HTTP/datacop.domain.com@DOMAIN.COM ^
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
addent -password -p HTTP/datacop.domain.com@DOMAIN.COM -k 1 -e aes256-cts-hmac-sha1-96
addent -password -p HTTP/datacop.domain.com@DOMAIN.COM -k 1 -e aes128-cts-hmac-sha1-96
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
    Örneğin <code>*.domain.local</code> değeri, <code>datacop.domain.local</code>, 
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
    <li>DataCop uygulamasının URL'sine gidin (örn: <code>https://datacop.domain.local</code>)</li>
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
kinit -kt /app/keytabs/http.keytab HTTP/datacop.domain.com@DOMAIN.COM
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
            <li><strong>Service Principal Name (SPN):</strong> <code>HTTP/datacop.domain.com</code></li>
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
        <td>Mevcut SPN'i kontrol edin: <code>setspn -Q HTTP/datacop.domain.com</code><br>
        Gerekirse mevcut SPN'i silin: <code>setspn -D HTTP/datacop.domain.com DOMAIN\\user</code></td>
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
setspn -A HTTP/datacop.domain.com DOMAIN\\svc-datacop

# Verify SPN was created
setspn -L DOMAIN\\svc-datacop
</pre>

<h4>Method 2: Using ADSI Edit</h4>
<ol>
    <li>Open ADSI Edit</li>
    <li>Find the service account</li>
    <li>Right-click → Properties</li>
    <li>Edit the <code>servicePrincipalName</code> property</li>
    <li>Add <code>HTTP/datacop.domain.com</code></li>
</ol>

<div class="warning">
    <strong>Warning:</strong> SPN format is critical. Hostname and domain name must match exactly. 
    Example: <code>HTTP/datacop.company.local</code>
</div>

<h3>3.3 Creating Keytab File</h3>
<p>The keytab file is used for Kerberos authentication on the Linux server.</p>

<h4>Using ktpass on Windows Server</h4>
<ol>
    <li><strong>Remote Server Administration Tools (RSAT)</strong> must be installed on Windows Server</li>
    <li>Open Command Prompt as <strong>Administrator</strong></li>
    <li>Run the following command:
<pre>
ktpass -princ HTTP/datacop.domain.com@DOMAIN.COM ^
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
addent -password -p HTTP/datacop.domain.com@DOMAIN.COM -k 1 -e aes256-cts-hmac-sha1-96
addent -password -p HTTP/datacop.domain.com@DOMAIN.COM -k 1 -e aes128-cts-hmac-sha1-96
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
    <strong>Note:</strong> Using wildcard format (<code>*.domain.local</code>) allows you to add all sub-domains and hostnames of your domain to the allowlist in one go. For example, the value <code>*.domain.local</code> covers <code>datacop.domain.local</code>, <code>server1.domain.local</code>, and all other hostnames.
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
    <li>Navigate to the DataCop application's URL (e.g., <code>https://datacop.domain.local</code>)</li>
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
kinit -kt /app/keytabs/http.keytab HTTP/datacop.domain.com@DOMAIN.COM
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
            <li><strong>Service Principal Name (SPN):</strong> <code>HTTP/datacop.domain.com</code></li>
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
        <td>Check existing SPN: <code>setspn -Q HTTP/datacop.domain.com</code><br>
        If needed, delete existing SPN: <code>setspn -D HTTP/datacop.domain.com DOMAIN\\user</code></td>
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

