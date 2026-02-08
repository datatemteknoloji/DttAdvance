# Nginx Kullanımı (Opsiyonel)

## Neden Nginx?

Nginx reverse proxy olarak şu durumlarda faydalıdır:

1. **Production Deployment**: 
   - SSL/TLS termination (HTTPS)
   - Tek entry point (port 80/443)
   - Static file serving optimizasyonu

2. **Load Balancing**: 
   - Birden fazla backend instance'ı arasında yük dağıtımı

3. **Security**: 
   - Rate limiting
   - DDoS koruması
   - IP whitelisting

## Development'ta Nginx Gerekli Değil

Development ortamında:
- Frontend: http://localhost:3000 (doğrudan erişim)
- Backend: http://localhost:8000 (doğrudan erişim)
- API Docs: http://localhost:8000/docs

## Nginx'i Aktif Etmek İçin

`docker-compose.yml` dosyasında nginx servisinin yorumlarını kaldırın:

```yaml
nginx:
  image: nginx:alpine
  container_name: nginx
  volumes:
    - ./docker/nginx/nginx.conf:/etc/nginx/conf.d/default.conf
  ports:
    - "80:80"
  depends_on:
    - fastapi-backend
    - react-frontend
  networks:
    - datacop-network
```

Sonra:
```bash
docker compose up -d nginx
```

## Production'da Nginx Kullanımı

Production ortamında SSL sertifikaları ekleyin ve nginx.conf'u güncelleyin:

```nginx
server {
    listen 443 ssl http2;
    server_name yourdomain.com;
    
    ssl_certificate /etc/nginx/ssl/cert.pem;
    ssl_certificate_key /etc/nginx/ssl/key.pem;
    
    # ... rest of config
}
```

## Sonuç

**Development**: Nginx kullanmadan devam edebilirsiniz.
**Production**: Nginx kullanmanız önerilir (SSL, güvenlik, performans).

