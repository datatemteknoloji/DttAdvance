# Docker Altyapısı

Bu klasör Docker Compose dosyalarını ve Docker konfigürasyonlarını içerir.

## Klasör Yapısı

```
/datacop/docker/
├── docker-compose.yml      # Ana compose dosyası
├── ansible-worker/         # Ansible worker Dockerfile ve kodu
│   ├── Dockerfile
│   └── ansible_worker.py
└── nginx/                  # Nginx konfigürasyonu (opsiyonel)
    └── nginx.conf
```

## Kullanım

Tüm `docker compose` komutlarını bu klasörden çalıştırın:

```bash
cd /datacop/docker
docker compose up -d --build
docker compose ps
docker compose logs
docker compose down
```

## Path Yapısı

Docker-compose.yml dosyası `/datacop/docker` klasöründen çalıştırıldığı için:
- `../backend` -> `/datacop/backend`
- `../frontend` -> `/datacop/frontend`
- `./ansible-worker` -> `/datacop/docker/ansible-worker`
- `./nginx/nginx.conf` -> `/datacop/docker/nginx/nginx.conf`

## Environment Variables

`.env` dosyasını bu klasörde oluşturun:

```bash
cd /datacop/docker
cat > .env << EOF
ENCRYPTION_KEY=your-encryption-key-here
SECRET_KEY=your-secret-key-here
EOF
```

## Not

Eğer `docker-compose.yml` dosyasını başka bir yerden çalıştırıyorsanız, path'leri ona göre ayarlayın.

**Not**: Bu proje Docker Compose V2 plugin kullanıyor (`docker compose` komutu, `docker-compose` değil).
