%%bash
# infra/colab/ssh-cell.sh: paste this whole file into one Colab cell (GPU runtime) and run it. It lets Claude in
# over SSH with one key (no passwords) through a Cloudflare tunnel, and prints the address to send back.
set -e
KEY='ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAICcCMfTfXw/bqKWuctC6EpjyFQliOodIVqR4SfOgLdhs sam-colab'
apt-get -qq update > /dev/null && apt-get -qq install -y openssh-server tmux > /dev/null
mkdir -p /root/.ssh /run/sshd && chmod 700 /root/.ssh
echo "$KEY" > /root/.ssh/authorized_keys && chmod 600 /root/.ssh/authorized_keys
# a login shell doesn't get the notebook's GPU paths without these
{ echo "PATH=$PATH"; echo "LD_LIBRARY_PATH=$LD_LIBRARY_PATH"; } > /root/.ssh/environment
printf 'PasswordAuthentication no\nKbdInteractiveAuthentication no\nPermitRootLogin prohibit-password\nPermitUserEnvironment yes\n' \
  > /etc/ssh/sshd_config.d/sam.conf
pgrep -x sshd > /dev/null || /usr/sbin/sshd
[ -x /usr/local/bin/cloudflared ] || { wget -q -O /usr/local/bin/cloudflared \
  https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64; chmod +x /usr/local/bin/cloudflared; }
pgrep -f 'url ssh://' > /dev/null || setsid nohup cloudflared tunnel --no-autoupdate --url ssh://localhost:22 \
  > /content/ssh-tunnel.log 2>&1 &
for i in $(seq 1 30); do
  h=$(grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' /content/ssh-tunnel.log | head -1 || true)
  [ -n "$h" ] && break; sleep 2
done
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader
df -h /content | tail -1
echo "Send this to Claude: ${h#https://}"
