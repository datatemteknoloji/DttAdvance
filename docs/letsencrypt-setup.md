# Let's Encrypt SSL Sertifikası Kurulum Rehberi

## Önkoşullar
1. Domain adınızın (datacop.datatem.local) DNS'te bu sunucuya (192.168.1.64) işaret etmesi gerekiyor
2. Port 80 ve 443'ün dışarıdan erişilebilir olması gerekiyor
3. Certbot kurulu olmalı

## Adım 1: Certbot Kurulumu

```bash
# Certbot'u yükle
sudo dnf install certbot python3-certbot-nginx -y
# veya
sudo apt-get install certbot python3-certbot-nginx -y
```

## Adım 2: Nginx'i Geçici Olarak Durdur (Sadece ilk kurulum için)

```bash
docker stop nginx
```

## Adım 3: Sertifika Al

```bash
# Standalone mod ile sertifika al (nginx durdurulmuş olmalı)
sudo certbot certonly --standalone -d datacop.datatem.local

# Veya nginx plugin ile (nginx çalışırken)
sudo certbot --nginx -d datacop.datatem.local
```

## Adım 4: Sertifikaları Docker Volume'a Kopyala

```bash
# Sertifikalar genellikle şurada olur:
# /etc/letsencrypt/live/datacop.datatem.local/fullchain.pem
# /etc/letsencrypt/live/datacop.datatem.local/privkey.pem

# Docker volume'a kopyala
sudo cp /etc/letsencrypt/live/datacop.datatem.local/fullchain.pem /datacop/docker/nginx/ssl/cert.pem
sudo cp /etc/letsencrypt/live/datacop.datatem.local/privkey.pem /datacop/docker/nginx/ssl/key.pem

# İzinleri düzelt
sudo chmod 644 /datacop/docker/nginx/ssl/cert.pem
sudo chmod 600 /datacop/docker/nginx/ssl/key.pem
```

## Adım 5: Nginx'i Başlat

```bash
docker start nginx
```

## Adım 6: Otomatik Yenileme (Cron Job)

Let's Encrypt sertifikaları 90 günde bir yenilenir. Otomatik yenileme için:

```bash
# Cron job ekle
sudo crontab -e

# Şu satırı ekle (her gün kontrol et, 30 gün kala yenile)
0 0 * * * certbot renew --quiet --deploy-hook "cp /etc/letsencrypt/live/datacop.datatem.local/fullchain.pem /datacop/docker/nginx/ssl/cert.pem && cp /etc/letsencrypt/live/datacop.datatem.local/privkey.pem /datacop/docker/nginx/ssl/key.pem && docker exec nginx nginx -s reload"
```

## Alternatif: Docker Container İçinde Certbot

Eğer certbot'u host'ta kurmak istemiyorsanız, docker container kullanabilirsiniz:

```bash
# Certbot container ile sertifika al
docker run -it --rm \
  -v /datacop/docker/nginx/ssl:/etc/letsencrypt \
  -v /var/lib/letsencrypt:/var/lib/letsencrypt \
  certbot/certbot certonly --standalone -d datacop.datatem.local
```

## Notlar

- **Internal Domain (datatem.local)**: Let's Encrypt sadece public domain'ler için çalışır. Eğer `datatem.local` internal bir domain ise, Let's Encrypt kullanılamaz.
- **Alternatif**: Internal domain için kendi CA'nızı kurmanız veya self-signed sertifikayı kullanmaya devam etmeniz gerekir.


