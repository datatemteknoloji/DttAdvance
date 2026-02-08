#!/bin/bash

/usr/bin/dnf install realmd sssd oddjob oddjob-mkhomedir adcli samba-common-tools krb5-workstation authselect-compat -y


/usr/sbin/realm discover datatem.local
/usr/sbin/realm join -U administrator datatem.local --verbose <<<'Kim13Sun'

/usr/bin/systemctl enable sssd
/usr/bin/systemctl start sssd

/usr/sbin/authconfig --enablemkhomedir --update

/usr/bin/sed -i \
  -e 's/use_fully_qualified_names = True/use_fully_qualified_names = False/' \
  -e 's|fallback_homedir = /home/%u@%d|fallback_homedir = /home/%u|' \
  /etc/sssd/sssd.conf

echo "override_homedir = /home/%u" >> /etc/sssd/sssd.conf

/usr/bin/systemctl restart sssd
/usr/bin/sss_cache -E

/usr/bin/id -a emirhan
