#!/usr/bin/env python3
"""
License Generation Script
Creates and signs license files for DataCop Enterprise Platform

Usage:
    # Interactive mode (no parameters)
    python3 scripts/generate_license.py
    
    # Command-line mode (with parameters)
    python3 scripts/generate_license.py \\
        --license-id "LIC-2026-001" \\
        --customer "Acme Corporation" \\
        --type "enterprise" \\
        --period "yearly" \\
        --months 12 \\
        --private-key scripts/license_private_key.pem \\
        --output license.json \\
        --grace-period 30

Requirements:
    - cryptography library: pip install cryptography
    - RSA private key in PEM format (optionally password-protected)
"""
import json
import argparse
import sys
import getpass
from datetime import datetime, timedelta, timezone
from pathlib import Path

# PEM bundled with this script — must match backend .env LICENSE_PUBLIC_KEY (scripts/license_public_key.pem)
_SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_PRIVATE_KEY_PATH = _SCRIPT_DIR / "license_private_key.pem"

try:
    import base64
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa, padding
    from cryptography.hazmat.backends import default_backend
except ImportError:
    print("Error: cryptography library not installed. Install it with: pip install cryptography")
    sys.exit(1)


def get_user_input(prompt: str, default: str = None, validator=None) -> str:
    """Get user input with optional default and validation"""
    if default:
        full_prompt = f"{prompt} [{default}]: "
    else:
        full_prompt = f"{prompt}: "
    
    while True:
        value = input(full_prompt).strip()
        
        if not value and default:
            value = default
        
        if not value:
            print("❌ This field is required. Please enter a value.")
            continue
        
        if validator:
            try:
                validator(value)
            except ValueError as e:
                print(f"❌ {e}")
                continue
        
        return value


def get_choice(prompt: str, choices: list, default: str = None) -> str:
    """Get user choice from a list"""
    print(f"\n{prompt}")
    for i, choice in enumerate(choices, 1):
        marker = " (default)" if choice == default else ""
        print(f"  {i}. {choice}{marker}")
    
    while True:
        if default:
            user_input = input(f"Enter choice [1-{len(choices)}] (default: {default}): ").strip()
        else:
            user_input = input(f"Enter choice [1-{len(choices)}]: ").strip()
        
        if not user_input and default:
            return default
        
        try:
            choice_index = int(user_input) - 1
            if 0 <= choice_index < len(choices):
                return choices[choice_index]
            else:
                print(f"❌ Please enter a number between 1 and {len(choices)}")
        except ValueError:
            if user_input in choices:
                return user_input
            print(f"❌ Invalid choice. Please enter a number or one of: {', '.join(choices)}")


def get_integer(prompt: str, min_value: int = None, max_value: int = None, default: int = None) -> int:
    """Get integer input with validation"""
    while True:
        if default is not None:
            user_input = input(f"{prompt} [{default}]: ").strip()
        else:
            user_input = input(f"{prompt}: ").strip()
        
        if not user_input and default is not None:
            return default
        
        try:
            value = int(user_input)
            if min_value is not None and value < min_value:
                print(f"❌ Value must be at least {min_value}")
                continue
            if max_value is not None and value > max_value:
                print(f"❌ Value must be at most {max_value}")
                continue
            return value
        except ValueError:
            print("❌ Please enter a valid number")


def load_private_key_with_passphrase(private_key_path: str, password: bytes = None):
    """Load private key, trying with and without passphrase"""
    with open(private_key_path, 'rb') as f:
        key_data = f.read()
    
    # Try without password first
    if password is None:
        try:
            return serialization.load_pem_private_key(
                key_data,
                password=None,
                backend=default_backend()
            )
        except (ValueError, TypeError):
            # Key is password-protected, ask for passphrase
            passphrase = getpass.getpass("Private key is password-protected. Enter passphrase: ")
            password = passphrase.encode('utf-8') if passphrase else None
    
    # Try with password
    try:
        return serialization.load_pem_private_key(
            key_data,
            password=password,
            backend=default_backend()
        )
    except (ValueError, TypeError) as e:
        error_msg = str(e).lower()
        if "bad decrypt" in error_msg or "incorrect password" in error_msg:
            raise ValueError("Incorrect passphrase for private key")
        raise ValueError(f"Failed to load private key: {e}")


def generate_license(
    license_id: str,
    customer_name: str,
    license_type: str,
    subscription_period: str,
    months: int,
    private_key_path: str,
    output_path: str,
    grace_period_days: int = 30,
    private_key_password: bytes = None
):
    """Generate and sign license file"""
    # Validate inputs
    if license_type not in ["trial", "standard", "enterprise"]:
        raise ValueError(f"Invalid license_type: {license_type}. Must be one of: trial, standard, enterprise")
    
    if subscription_period not in ["monthly", "yearly"]:
        raise ValueError(f"Invalid subscription_period: {subscription_period}. Must be one of: monthly, yearly")
    
    if months < 1:
        raise ValueError("months must be >= 1")
    
    # Validate license ID format (optional but recommended)
    if not license_id or len(license_id) < 5:
        raise ValueError("License ID must be at least 5 characters")
    
    # Check private key file exists
    private_key_file = Path(private_key_path)
    if not private_key_file.exists():
        raise FileNotFoundError(f"Private key file not found: {private_key_path}")
    
    # Read private key (with passphrase support)
    try:
        with open(private_key_path, 'rb') as f:
            key_data = f.read()
        
        # Try to load with provided password (or None if not password-protected)
        try:
            private_key = serialization.load_pem_private_key(
                key_data,
                password=private_key_password,
                backend=default_backend()
            )
        except (ValueError, TypeError) as e:
            error_msg = str(e).lower()
            if "password was not given" in error_msg or "encrypted" in error_msg or "typeerror" in error_msg:
                # Key is password-protected but no password provided
                # In command-line mode (not interactive), use load_private_key_with_passphrase to prompt
                if private_key_password is None:
                    # This should only happen in command-line mode, not interactive mode
                    private_key = load_private_key_with_passphrase(private_key_path, None)
                else:
                    # Password was provided but incorrect
                    raise ValueError(f"Failed to load private key with provided password: {e}")
            else:
                raise ValueError(f"Failed to load private key: {e}")
    except FileNotFoundError:
        raise FileNotFoundError(f"Private key file not found: {private_key_path}")
    except Exception as e:
        if isinstance(e, ValueError):
            raise
        raise ValueError(f"Failed to load private key: {e}")
    
    # Calculate dates
    now = datetime.now(timezone.utc)
    if subscription_period == "monthly":
        expires_at = now + timedelta(days=months * 30)
    else:  # yearly
        expires_at = now + timedelta(days=months * 365)
    
    # Format dates as ISO 8601 with Z suffix (UTC)
    # isoformat() already includes timezone, so we need to format it manually
    def format_iso_with_z(dt: datetime) -> str:
        """Format datetime as ISO 8601 with Z suffix (UTC)"""
        if dt.tzinfo is None:
            # Naive datetime, assume UTC
            return dt.strftime('%Y-%m-%dT%H:%M:%S.%f') + 'Z'
        else:
            # Timezone-aware datetime, convert to UTC and format
            utc_dt = dt.astimezone(timezone.utc)
            return utc_dt.strftime('%Y-%m-%dT%H:%M:%S.%f') + 'Z'
    
    # Create license JSON (without signature)
    license_data = {
        "license_version": "1.0",
        "license_id": license_id,
        "license_type": license_type,
        "subscription_period": subscription_period,
        "customer": {
            "name": customer_name
        },
        "validity": {
            "issued_at": format_iso_with_z(now),
            "starts_at": format_iso_with_z(now),
            "expires_at": format_iso_with_z(expires_at),
            "grace_period_days": grace_period_days
        }
    }
    
    # Sign license (create signature from JSON without signature field)
    license_json_str = json.dumps(license_data, sort_keys=True, separators=(',', ':'))
    license_bytes = license_json_str.encode('utf-8')
    
    try:
        signature = private_key.sign(
            license_bytes,
            padding.PSS(
                mgf=padding.MGF1(hashes.SHA256()),
                salt_length=padding.PSS.MAX_LENGTH
            ),
            hashes.SHA256()
        )
    except Exception as e:
        raise ValueError(f"Failed to sign license: {e}")
    
    # Add signature
    license_data["signature"] = {
        "algorithm": "RSA-SHA256",
        "value": base64.b64encode(signature).decode('utf-8')
    }
    
    # Write license file
    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)
    
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(license_data, f, indent=2, ensure_ascii=False)
    
    print("=" * 70)
    print("License Generated Successfully!")
    print("=" * 70)
    print(f"License ID:        {license_id}")
    print(f"Customer:         {customer_name}")
    print(f"License Type:     {license_type}")
    print(f"Period:           {subscription_period}")
    print(f"Duration:         {months} {'month(s)' if subscription_period == 'monthly' else 'year(s)'}")
    print(f"Issued At:        {format_iso_with_z(now)}")
    print(f"Expires At:       {format_iso_with_z(expires_at)}")
    print(f"Grace Period:     {grace_period_days} days")
    print(f"Output File:      {output_path}")
    print("=" * 70)
    print("\nNext Steps:")
    print("1. Upload the license file via Frontend: Settings → License → Upload License")
    print("2. Or use API: POST /api/v1/license/upload (root user required)")
    print("=" * 70)


def generate_key_pair(output_dir: str = ".", use_passphrase: bool = False):
    """Generate RSA key pair for license signing"""
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import BestAvailableEncryption
    
    print("Generating RSA key pair (2048 bits)...")
    
    # Generate private key
    private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
        backend=default_backend()
    )
    
    # Ask for passphrase if requested
    password = None
    if use_passphrase:
        passphrase = getpass.getpass("Enter passphrase for private key (leave empty for no encryption): ")
        if passphrase:
            password = passphrase.encode('utf-8')
            print("✅ Private key will be encrypted with passphrase")
        else:
            print("⚠️  Private key will NOT be encrypted")
    
    # Serialize private key
    if password:
        encryption_algorithm = BestAvailableEncryption(password)
    else:
        encryption_algorithm = serialization.NoEncryption()
    
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=encryption_algorithm
    )
    
    # Get public key
    public_key = private_key.public_key()
    public_pem = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo
    )
    
    # Write keys
    private_key_path = Path(output_dir) / "license_private_key.pem"
    public_key_path = Path(output_dir) / "license_public_key.pem"
    
    with open(private_key_path, 'wb') as f:
        f.write(private_pem)
    private_key_path.chmod(0o600)  # Read-only for owner
    
    with open(public_key_path, 'wb') as f:
        f.write(public_pem)
    
    # Generate base64 encoded public key for .env file
    public_key_base64 = base64.b64encode(public_pem).decode('utf-8')
    
    print("=" * 70)
    print("RSA Key Pair Generated Successfully!")
    print("=" * 70)
    print(f"Private Key:      {private_key_path}")
    print(f"Public Key:       {public_key_path}")
    print("=" * 70)
    print("\nAdd this to your .env file:")
    print("=" * 70)
    print(f"LICENSE_PUBLIC_KEY={public_key_base64}")
    print("=" * 70)
    print("\n⚠️  IMPORTANT:")
    print("  - Keep private key SECURE and NEVER share it")
    if password:
        print("  - Remember the passphrase - you'll need it to use this key")
    print("  - Public key will be used by backend to verify licenses")
    print("  - Restart backend after adding LICENSE_PUBLIC_KEY to .env")
    print("=" * 70)
    
    return str(private_key_path), str(public_key_path)


def interactive_license_generation():
    """Interactive license generation mode"""
    print("=" * 70)
    print("DataCop License Generation - Interactive Mode")
    print("=" * 70)
    print()
    
    # Default: PEM next to this script (same pair as scripts/license_public_key.pem / LICENSE_PUBLIC_KEY)
    default_private_key = (
        str(DEFAULT_PRIVATE_KEY_PATH) if DEFAULT_PRIVATE_KEY_PATH.exists() else None
    )
    private_key_path = get_user_input(
        "Private key path",
        default=default_private_key,
        validator=lambda x: Path(x).exists() or (_ for _ in ()).throw(ValueError(f"File not found: {x}"))
    )
    
    if not Path(private_key_path).exists():
        print(f"\n❌ Private key not found: {private_key_path}")
        generate_keys = input("Do you want to generate a new key pair? (y/n): ").strip().lower()
        if generate_keys == 'y':
            use_passphrase = input("Do you want to encrypt the private key with a passphrase? (y/n): ").strip().lower() == 'y'
            generate_key_pair(".", use_passphrase=use_passphrase)
            print("\n✅ Key pair generated. Please run the script again.")
            return
        else:
            print("❌ Cannot proceed without private key. Exiting.")
            sys.exit(1)
    
    # Check if private key is password-protected and get passphrase if needed
    private_key_password = None
    try:
        # Read key file first
        with open(private_key_path, 'rb') as f:
            key_data = f.read()
    except FileNotFoundError:
        print(f"❌ Private key file not found: {private_key_path}")
        sys.exit(1)
    except Exception as e:
        print(f"❌ Failed to read private key file: {e}")
        sys.exit(1)
    
    # Try to load without password first
    try:
        serialization.load_pem_private_key(key_data, password=None, backend=default_backend())
        print("✅ Private key is not password-protected")
        # private_key_password remains None
    except (ValueError, TypeError) as e:
        # Key might be password-protected (ValueError or TypeError can be raised)
        error_msg = str(e).lower()
        if "password was not given" in error_msg or "encrypted" in error_msg or "bad decrypt" in error_msg or "typeerror" in error_msg:
            # Key is definitely password-protected
            print("\n🔒 Private key is password-protected.")
            passphrase = getpass.getpass("Enter passphrase: ")
            if not passphrase:
                print("❌ Passphrase is required for encrypted private key. Exiting.")
                sys.exit(1)
            private_key_password = passphrase.encode('utf-8')
            # Verify passphrase works
            try:
                serialization.load_pem_private_key(key_data, password=private_key_password, backend=default_backend())
                print("✅ Passphrase verified")
            except (ValueError, TypeError) as ve:
                error_msg_verify = str(ve).lower()
                if "bad decrypt" in error_msg_verify or "incorrect password" in error_msg_verify:
                    print("❌ Incorrect passphrase. Exiting.")
                    sys.exit(1)
                else:
                    print(f"❌ Failed to load private key: {ve}")
                    sys.exit(1)
        else:
            # Some other error
            print(f"❌ Failed to load private key: {e}")
            sys.exit(1)
    
    # License ID
    default_license_id = f"LIC-{datetime.now().strftime('%Y%m%d')}-001"
    license_id = get_user_input(
        "License ID",
        default=default_license_id,
        validator=lambda x: len(x) >= 5 or ValueError("License ID must be at least 5 characters")
    )
    
    # Customer name
    customer_name = get_user_input("Customer name")
    
    # License type
    license_type = get_choice(
        "License type",
        choices=["trial", "standard", "enterprise"],
        default="enterprise"
    )
    
    # Subscription period
    subscription_period = get_choice(
        "Subscription period",
        choices=["monthly", "yearly"],
        default="yearly"
    )
    
    # Duration
    if subscription_period == "monthly":
        months = get_integer(
            "Number of months (1-12)",
            min_value=1,
            max_value=12,
            default=12
        )
    else:  # yearly
        months = get_integer(
            "Number of years (1-5)",
            min_value=1,
            max_value=5,
            default=1
        )
    
    # Grace period
    grace_period = get_integer(
        "Grace period (days)",
        min_value=0,
        max_value=365,
        default=30
    )
    
    # Output file
    default_output = f"{customer_name.lower().replace(' ', '_').replace('/', '_')}_license.json"
    output_path = get_user_input("Output file path", default=default_output)
    
    # Confirm
    print("\n" + "=" * 70)
    print("License Summary")
    print("=" * 70)
    print(f"License ID:        {license_id}")
    print(f"Customer:         {customer_name}")
    print(f"License Type:     {license_type}")
    print(f"Period:           {subscription_period}")
    print(f"Duration:         {months} {'month(s)' if subscription_period == 'monthly' else 'year(s)'}")
    print(f"Grace Period:     {grace_period} days")
    print(f"Private Key:      {private_key_path}")
    print(f"Output File:      {output_path}")
    print("=" * 70)
    
    confirm = input("\nProceed with license generation? (y/n): ").strip().lower()
    if confirm != 'y':
        print("❌ License generation cancelled.")
        sys.exit(0)
    
    # Generate license (with passphrase if needed)
    try:
        generate_license(
            license_id=license_id,
            customer_name=customer_name,
            license_type=license_type,
            subscription_period=subscription_period,
            months=months,
            private_key_path=private_key_path,
            output_path=output_path,
            grace_period_days=grace_period,
            private_key_password=private_key_password
        )
    except Exception as e:
        print(f"\n❌ Error generating license: {e}\n", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Generate license file for DataCop Enterprise Platform",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Generate RSA key pair first
  python3 scripts/generate_license.py --generate-keys
  
  # Generate a 1-year enterprise license
  python3 scripts/generate_license.py \\
    --license-id "LIC-2026-001" \\
    --customer "Acme Corporation" \\
    --type "enterprise" \\
    --period "yearly" \\
    --months 12 \\
    --private-key scripts/license_private_key.pem \\
    --output license.json
  
  # Generate a 1-month trial license
  python3 scripts/generate_license.py \\
    --license-id "TRIAL-2026-001" \\
    --customer "Test Company" \\
    --type "trial" \\
    --period "monthly" \\
    --months 1 \\
    --private-key scripts/license_private_key.pem \\
    --output trial_license.json \\
    --grace-period 30
        """
    )
    
    parser.add_argument("--generate-keys", action="store_true", help="Generate RSA key pair")
    parser.add_argument("--use-passphrase", action="store_true", help="Encrypt private key with passphrase (key generation)")
    parser.add_argument("--license-id", help="Unique license ID (e.g., LIC-2026-001)")
    parser.add_argument("--customer", help="Customer name")
    parser.add_argument("--type", choices=["trial", "standard", "enterprise"], help="License type")
    parser.add_argument("--period", choices=["monthly", "yearly"], help="Subscription period")
    parser.add_argument("--months", type=int, help="Number of months/years")
    parser.add_argument(
        "--private-key",
        help=f"Path to RSA private key PEM (interactive default: {DEFAULT_PRIVATE_KEY_PATH})",
    )
    parser.add_argument("--output", help="Output license file path")
    parser.add_argument("--grace-period", type=int, default=30, help="Grace period days (default: 30)")
    parser.add_argument("--key-output-dir", default=".", help="Output directory for key generation (default: current directory)")
    
    args = parser.parse_args()
    
    try:
        if args.generate_keys:
            generate_key_pair(args.key_output_dir, use_passphrase=args.use_passphrase)
        elif not any([args.license_id, args.customer, args.type, args.period, args.months, args.private_key, args.output]):
            # No arguments provided, use interactive mode
            interactive_license_generation()
        else:
            # Command-line mode - validate required arguments
            if not args.license_id:
                parser.error("--license-id is required")
            if not args.customer:
                parser.error("--customer is required")
            if not args.type:
                parser.error("--type is required")
            if not args.period:
                parser.error("--period is required")
            if not args.months:
                parser.error("--months is required")
            if not args.private_key:
                parser.error("--private-key is required")
            if not args.output:
                parser.error("--output is required")
            
            generate_license(
                license_id=args.license_id,
                customer_name=args.customer,
                license_type=args.type,
                subscription_period=args.period,
                months=args.months,
                private_key_path=args.private_key,
                output_path=args.output,
                grace_period_days=args.grace_period
            )
    except Exception as e:
        print(f"\n❌ Error: {e}\n", file=sys.stderr)
        sys.exit(1)

