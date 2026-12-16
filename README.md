# Corta Aí — MVP de clipes com IA

Site que transforma um vídeo do YouTube em clipes verticais prontos para
Shorts, Reels e TikTok.

## Como funciona

1. Você cola o link de um vídeo público do YouTube (até 2h).
2. O servidor baixa o vídeo (até 720p) e as legendas com **yt-dlp**.
3. A análise pontua cada trecho da transcrição: frases de impacto,
   perguntas, palavras-gatilho, ritmo de fala e números. Sem legenda,
   usa os picos de energia do áudio.
4. Os melhores trechos são cortados com **FFmpeg** em vertical 9:16,
   com fundo desfocado e legenda queimada em blocos curtos.
5. Cada clipe sai com nota de potencial, título sugerido e hashtags.

## Rodar localmente

Pré-requisitos: Python 3.10+ e FFmpeg instalados.

Jeito fácil: dê dois cliques em **`iniciar.bat`** (Windows) ou rode
**`./iniciar.sh`** (Mac/Linux). Ele prepara o ambiente na primeira vez,
sobe o servidor e abre http://localhost:8765 no navegador.

> Abrir só o `public/index.html` direto do arquivo **não funciona**
> (dá "Failed to fetch"): a página precisa do servidor rodando para
> baixar e cortar o vídeo.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py
# abre http://localhost:8765
```

## Colocar online (Oracle Cloud Always Free)

O caminho escolhido: uma VM gratuita da Oracle (Ampere A1, Ubuntu)
rodando o site e o backend juntos — o `app.py` entrega a página em
`/` e a API em `/api`, na mesma origem.

1. Crie a conta em [oracle.com/cloud/free](https://www.oracle.com/cloud/free/)
   (pede cartão só para verificação; dentro do Always Free não cobra).
   Escolha a região **Brazil East (São Paulo)** — ela não pode mudar depois.
2. Crie a instância: **Compute > Instances > Create instance**, imagem
   **Ubuntu**, shape **VM.Standard.A1.Flex** com **2 OCPUs e 12 GB**
   (limite do Always Free numa conta gratuita), e cole a chave SSH
   pública de quem vai administrar em **Add SSH keys > Paste public keys**.
3. Na **Security List** da VCN, adicione regras de entrada
   (ingress) `0.0.0.0/0` TCP nas portas **80** e **443**.
4. Na VM, rode o instalador (instala Docker, sobe o app e o Caddy com
   HTTPS automático num domínio `*.sslip.io` derivado do IP):

```bash
curl -fsSL https://raw.githubusercontent.com/Luiz069/corta-ai/main/deploy/oracle-setup.sh | bash
```

Para atualizar depois: `corta-ai-update` (git pull + rebuild).

Alternativas já preparadas no repositório: **Railway** (`railway.json`,
plano Free com US$ 5 de uso/mês, sem cartão, dorme sem uso) e
**Render** (`render.yaml`, Free, dorme sem uso e é bem fraco).
Site na Vercel sozinho não funciona: baixar e cortar vídeo leva
minutos e usa FFmpeg, o que não cabe nas funções serverless dela.

## Limites do MVP

- Só vídeos públicos; privado/membros/ao vivo não funciona.
- O YouTube pode bloquear downloads de alguns vídeos (anti-bot).
- Use vídeos seus ou com permissão — respeite direitos autorais.
- A "IA" desta versão é análise de transcrição + áudio no próprio
  servidor, sem custo de API. O próximo passo natural é plugar um
  modelo de linguagem para julgar os trechos e um transcritor
  (Whisper) para vídeos sem legenda.
