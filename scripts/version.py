#!/usr/bin/env python3
"""
Version management script for DttAdvance Enterprise Platform
Usage:
    python scripts/version.py get          # Mevcut versiyonu göster
    python scripts/version.py bump patch   # Patch versiyonu artır (1.0.0 -> 1.0.1)
    python scripts/version.py bump minor   # Minor versiyonu artır (1.0.0 -> 1.1.0)
    python scripts/version.py bump major   # Major versiyonu artır (1.0.0 -> 2.0.0)
    python scripts/version.py set 1.2.3    # Versiyonu manuel set et
"""

import re
import sys
import os
from pathlib import Path

# Proje root dizini
ROOT_DIR = Path(__file__).parent.parent
CONFIG_FILE = ROOT_DIR / "backend" / "app" / "core" / "config.py"
PACKAGE_JSON = ROOT_DIR / "frontend" / "package.json"


def get_current_version():
    """Mevcut versiyonu config.py'dan oku"""
    with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
        content = f.read()
        match = re.search(r'APP_VERSION:\s*str\s*=\s*Field\(default="([^"]+)"', content)
        if match:
            return match.group(1)
    return None


def update_version(new_version):
    """Versiyonu config.py ve package.json'da güncelle"""
    # Backend config.py
    with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
        content = f.read()
        content = re.sub(
            r'(APP_VERSION:\s*str\s*=\s*Field\(default=")[^"]+(")',
            f'\\g<1>{new_version}\\g<2>',
            content
        )
    
    with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
        f.write(content)
    
    # Frontend package.json (varsa)
    if PACKAGE_JSON.exists():
        with open(PACKAGE_JSON, 'r', encoding='utf-8') as f:
            content = f.read()
            content = re.sub(
                r'("version":\s*")[^"]+(")',
                f'\\g<1>{new_version}\\g<2>',
                content
            )
        
        with open(PACKAGE_JSON, 'w', encoding='utf-8') as f:
            f.write(content)
    
    print(f"✅ Version updated to {new_version}")


def bump_version(current_version, bump_type):
    """Versiyonu artır"""
    parts = current_version.split('.')
    major, minor, patch = int(parts[0]), int(parts[1]), int(parts[2])
    
    if bump_type == 'major':
        major += 1
        minor = 0
        patch = 0
    elif bump_type == 'minor':
        minor += 1
        patch = 0
    elif bump_type == 'patch':
        patch += 1
    else:
        raise ValueError(f"Invalid bump type: {bump_type}")
    
    return f"{major}.{minor}.{patch}"


def main():
    if len(sys.argv) < 2:
        print("Usage: python scripts/version.py [get|bump|set] [args]")
        sys.exit(1)
    
    command = sys.argv[1]
    
    if command == 'get':
        version = get_current_version()
        if version:
            print(version)
        else:
            print("❌ Version not found", file=sys.stderr)
            sys.exit(1)
    
    elif command == 'bump':
        if len(sys.argv) < 3:
            print("Usage: python scripts/version.py bump [major|minor|patch]")
            sys.exit(1)
        
        bump_type = sys.argv[2]
        current_version = get_current_version()
        if not current_version:
            print("❌ Current version not found", file=sys.stderr)
            sys.exit(1)
        
        new_version = bump_version(current_version, bump_type)
        update_version(new_version)
        print(f"📦 Version bumped: {current_version} → {new_version}")
    
    elif command == 'set':
        if len(sys.argv) < 3:
            print("Usage: python scripts/version.py set X.Y.Z")
            sys.exit(1)
        
        new_version = sys.argv[2]
        if not re.match(r'^\d+\.\d+\.\d+$', new_version):
            print("❌ Invalid version format. Use X.Y.Z", file=sys.stderr)
            sys.exit(1)
        
        update_version(new_version)
    
    else:
        print(f"❌ Unknown command: {command}", file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()

