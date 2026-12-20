# Copy to env.sh and fill in after creating an API key (Profile -> My profile -> API keys -> Add API key).
# These values are not secrets. Keep the private key (.pem) out of the repo, e.g. in a password manager or Keychain,
# and point OCI_CLI_KEY_FILE at it when you run a script.
export OCI_CLI_TENANCY="ocid1.tenancy.oc1..CHANGE_ME"
export OCI_CLI_USER="ocid1.user.oc1..CHANGE_ME"
export OCI_CLI_FINGERPRINT="aa:bb:cc:dd:ee:ff:00:11:22:33:44:55:66:77:88:99"
export OCI_CLI_REGION="ap-singapore-2"          # your home region
export A1_AD=""                                 # availability domain: oci iam availability-domain list

# Machine to create. Check the current Always Free limits for your account before choosing:
# going over them on a Pay-As-You-Go account is billed.
export A1_OCPUS=1
export A1_MEM_GB=6
export A1_BOOT_GB=200
export A1_NAME="a1-main"
export SSH_PUBKEY="$HOME/.ssh/id_ed25519.pub"
export ALERT_EMAIL="you@example.com"            # budget alerts go here
