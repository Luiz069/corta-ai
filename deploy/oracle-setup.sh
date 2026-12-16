#!/usr/bin/env bash
# Corta Aí numa VM Oracle Cloud Always Free (Ubuntu ARM ou x86).
# Idempotente: pode rodar de novo para atualizar (git pull + rebuild).
# Sobe o app em Docker + Caddy com HTTPS automático num domínio
# gratuito derivado do IP público (ex.: 203-0-113-10.sslip.io).
# Pré-requisito na Oracle: liberar as portas 80 e 443 na Security List
# da VCN (ingress 0.0.0.0/0 TCP 80 e 443).
set -euo pipefail

REPO_URL="https://github.com/Luiz069/corta-ai.git"
APP_DIR="/opt/corta-ai"
CADDY_DIR="/opt/corta-caddy"

echo "==> Instalando Docker e dependências..."
export DEBIAN_FRONTEND=noninteractive
sudo apt-get update -y
sudo apt-get install -y docker.io git curl ca-certificates
sudo systemctl enable --now docker

echo "==> Baixando/atualizando o código..."
if [ -d "$APP_DIR/.git" ]; then
  sudo git -C "$APP_DIR" pull --ff-only
else
  sudo git clone "$REPO_URL" "$APP_DIR"
fi

echo "==> Construindo a imagem..."
sudo docker build -t corta-ai "$APP_DIR"

sudo docker network create corta-net 2>/dev/null || true
sudo docker volume create corta-data >/dev/null
sudo docker volume create caddy-data >/dev/null
sudo docker volume create caddy-config >/dev/null

echo "==> Subindo o Corta Aí..."
sudo docker rm -f corta-ai 2>/dev/null || true
sudo docker run -d \
  --name corta-ai \
  --restart unless-stopped \
  --network corta-net \
  -e PORT=8765 \
  -p 127.0.0.1:8765:8765 \
  -v corta-data:/app/data \
  corta-ai >/dev/null

echo "==> Descobrindo o IP público..."
PUBLIC_IP="$(curl -fsS --max-time 10 https://api.ipify.org || true)"
if [ -z "${PUBLIC_IP:-}" ]; then
  PUBLIC_IP="$(curl -fsS --max-time 10 -H 'Authorization: Bearer Oracle' \
    http://169.254.169.254/opc/v2/vnics/ 2>/dev/null \
    | grep -o '"publicIp": *"[^"]*"' | head -1 | cut -d'"' -f4 || true)"
fi
if [ -z "${PUBLIC_IP:-}" ]; then
  echo "Não consegui descobrir o IP público. O app está em http://127.0.0.1:8765" >&2
  exit 1
fi
DOMAIN="${PUBLIC_IP//./-}.sslip.io"

echo "==> Configurando HTTPS (Caddy) para $DOMAIN..."
sudo mkdir -p "$CADDY_DIR"
sudo tee "$CADDY_DIR/Caddyfile" >/dev/null <<EOF
$DOMAIN {
	encode gzip
	reverse_proxy corta-ai:8765
}
EOF
sudo docker rm -f corta-caddy 2>/dev/null || true
sudo docker run -d \
  --name corta-caddy \
  --restart unless-stopped \
  --network corta-net \
  -p 80:80 \
  -p 443:443 \
  -v "$CADDY_DIR/Caddyfile:/etc/caddy/Caddyfile:ro" \
  -v caddy-data:/data \
  -v caddy-config:/config \
  caddy:2-alpine >/dev/null

echo "==> Liberando 80/443 no firewall local (se houver)..."
if command -v iptables >/dev/null 2>&1; then
  sudo iptables -C INPUT -p tcp --dport 80 -j ACCEPT 2>/dev/null \
    || sudo iptables -I INPUT -p tcp --dport 80 -j ACCEPT || true
  sudo iptables -C INPUT -p tcp --dport 443 -j ACCEPT 2>/dev/null \
    || sudo iptables -I INPUT -p tcp --dport 443 -j ACCEPT || true
fi
if command -v ufw >/dev/null 2>&1 && sudo ufw status | grep -q "Status: active"; then
  sudo ufw allow 80/tcp >/dev/null || true
  sudo ufw allow 443/tcp >/dev/null || true
fi

echo "==> Comando de atualização: corta-ai-update"
sudo tee /usr/local/bin/corta-ai-update >/dev/null <<'EOF'
#!/usr/bin/env bash
exec bash /opt/corta-ai/deploy/oracle-setup.sh
EOF
sudo chmod +x /usr/local/bin/corta-ai-update

echo "==> Aguardando o app responder..."
for _ in $(seq 1 30); do
  if curl -fsS --max-time 3 http://127.0.0.1:8765/api/health >/dev/null 2>&1; then
    echo "App OK."
    break
  fi
  sleep 2
done
curl -fsS --max-time 5 http://127.0.0.1:8765/api/health || true
echo
echo "Pronto! Site: https://$DOMAIN"
echo "(O certificado HTTPS pode levar ~1 minuto na primeira vez.)"
