#!/bin/sh
# First boot: Docker + Compose, 2 GB swap (headroom for the JVM), key-only SSH,
# unattended security updates, and /opt/connecttr for the deploy files.
# Lightsail puts its own #!/bin/sh script in front of this one, so only plain sh works here.
set -eu
export DEBIAN_FRONTEND=noninteractive

apt-get update
apt-get install -y docker.io docker-compose-v2 unattended-upgrades
systemctl enable --now docker
usermod -aG docker ubuntu

if [ ! -f /swapfile ]; then
  fallocate -l 2G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
  sysctl -w vm.swappiness=10
  echo 'vm.swappiness=10' > /etc/sysctl.d/99-swappiness.conf
fi

sed -i 's/^#\?PasswordAuthentication .*/PasswordAuthentication no/' /etc/ssh/sshd_config
sed -i 's/^#\?PermitRootLogin .*/PermitRootLogin no/' /etc/ssh/sshd_config
cat > /etc/ssh/sshd_config.d/10-connecttr.conf <<'CONF'
PasswordAuthentication no
PermitRootLogin no
AllowUsers ubuntu
MaxAuthTries 3
LoginGraceTime 30
X11Forwarding no
CONF
sshd -t
systemctl reload ssh || true

# Security updates that need a restart get one at 09:00 UTC (about a minute of downtime)
cat > /etc/apt/apt.conf.d/52connecttr <<'CONF'
Unattended-Upgrade::Automatic-Reboot "true";
Unattended-Upgrade::Automatic-Reboot-Time "09:00";
CONF

# Keep container logs from filling the disk
cat > /etc/docker/daemon.json <<'JSON'
{ "log-driver": "json-file", "log-opts": { "max-size": "10m", "max-file": "3" } }
JSON
systemctl restart docker

mkdir -p /opt/connecttr
chown ubuntu:ubuntu /opt/connecttr
