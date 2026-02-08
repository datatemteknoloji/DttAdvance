#!/bin/bash
set -e

# Create symlink for keytab if it exists
if [ -f "/app/kerberos/http-datacop.keytab" ]; then
    ln -sf /app/kerberos/http-datacop.keytab /etc/krb5.keytab
    echo "Created symlink: /etc/krb5.keytab -> /app/kerberos/http-datacop.keytab"
fi

# Execute the main command
exec "$@"




