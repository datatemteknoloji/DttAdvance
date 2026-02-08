#!/bin/bash
# Test License Generation Script
# Bu script lisans oluşturma ve test sürecini otomatikleştirir

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

echo "=========================================="
echo "DataCop License Generation Test"
echo "=========================================="
echo ""

# 1. Check Python and cryptography
echo "Step 1: Checking dependencies..."
if ! python3 -c "import cryptography" 2>/dev/null; then
    echo "❌ cryptography library not found"
    echo "Installing cryptography..."
    pip3 install cryptography || {
        echo "❌ Failed to install cryptography. Please install manually:"
        echo "   pip3 install cryptography"
        exit 1
    }
fi
echo "✅ cryptography library found"
echo ""

# 2. Generate RSA key pair
echo "Step 2: Generating RSA key pair..."
if [ ! -f "license_private_key.pem" ]; then
    python3 scripts/generate_license.py --generate-keys --key-output-dir "$PROJECT_ROOT"
    echo "✅ RSA key pair generated"
else
    echo "⚠️  license_private_key.pem already exists, skipping key generation"
fi
echo ""

# 3. Check if LICENSE_PUBLIC_KEY is in .env
echo "Step 3: Checking LICENSE_PUBLIC_KEY in .env..."
if [ -f ".env" ] && grep -q "LICENSE_PUBLIC_KEY" .env; then
    echo "✅ LICENSE_PUBLIC_KEY found in .env"
else
    echo "⚠️  LICENSE_PUBLIC_KEY not found in .env"
    echo "   Generating public key base64..."
    if [ -f "license_public_key.pem" ]; then
        LICENSE_PUBLIC_KEY=$(base64 -w 0 < license_public_key.pem 2>/dev/null || base64 < license_public_key.pem)
        echo ""
        echo "Add this to your .env file:"
        echo "LICENSE_PUBLIC_KEY=${LICENSE_PUBLIC_KEY}"
        echo ""
        read -p "Do you want to add it to .env now? (y/n) " -n 1 -r
        echo
        if [[ $REPLY =~ ^[Yy]$ ]]; then
            echo "LICENSE_PUBLIC_KEY=${LICENSE_PUBLIC_KEY}" >> .env
            echo "✅ Added to .env"
            echo "⚠️  Don't forget to restart backend: docker compose restart fastapi-backend"
        fi
    fi
fi
echo ""

# 4. Generate test license
echo "Step 4: Generating test license..."
LICENSE_ID="TEST-$(date +%Y%m%d)-001"
python3 scripts/generate_license.py \
    --license-id "$LICENSE_ID" \
    --customer "DataCop Test Environment" \
    --type "trial" \
    --period "monthly" \
    --months 3 \
    --private-key license_private_key.pem \
    --output test_license.json \
    --grace-period 30

echo ""
echo "=========================================="
echo "✅ Test license generated: test_license.json"
echo "=========================================="
echo ""
echo "Next steps:"
echo "1. If LICENSE_PUBLIC_KEY was just added, restart backend:"
echo "   docker compose restart fastapi-backend"
echo ""
echo "2. Upload license via Frontend:"
echo "   - Login as root user"
echo "   - Go to Settings → License"
echo "   - Click 'Upload License'"
echo "   - Select test_license.json"
echo ""
echo "3. Or upload via API:"
echo "   curl -X POST 'http://localhost:8000/api/v1/license/upload' \\"
echo "     -H 'Authorization: Bearer YOUR_TOKEN' \\"
echo "     -F 'file=@test_license.json'"
echo ""
echo "4. Check license status:"
echo "   curl http://localhost:8000/api/v1/license/status"
echo ""

