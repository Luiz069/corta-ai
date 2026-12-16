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

## Colocar online (Vercel + backend)

São duas peças:

1. **Site (frontend) na Vercel** — importe este repositório na Vercel
   sem build. O `vercel.json` já aponta a saída para a pasta `public/`.
2. **Servidor (backend) fora da Vercel** — baixar e cortar vídeo leva
   minutos e usa FFmpeg, o que não cabe nas funções serverless da
   Vercel. Suba o backend com o `Dockerfile`/`render.yaml` no Render
   (New > Blueprint > este repositório), Railway, Fly.io ou uma VPS:

```bash
docker build -t corta-ai .
docker run -p 8765:8765 corta-ai
```

Depois, abra o site na Vercel, clique em **Configurar servidor** e
informe o endereço do backend (ex.: `https://corta-ai-backend.onrender.com`).

Atenção: baixar vídeos consome banda, disco e CPU. No plano gratuito
do Render o servidor "dorme" sem uso e demora ~1 minuto para acordar,
e o processamento é lento; para uso público de verdade, o ideal é uma
VPS ou plano pago, fila de trabalhos e limite por usuário.

## Limites do MVP

- Só vídeos públicos; privado/membros/ao vivo não funciona.
- O YouTube pode bloquear downloads de alguns vídeos (anti-bot).
- Use vídeos seus ou com permissão — respeite direitos autorais.
- A "IA" desta versão é análise de transcrição + áudio no próprio
  servidor, sem custo de API. O próximo passo natural é plugar um
  modelo de linguagem para julgar os trechos e um transcritor
  (Whisper) para vídeos sem legenda.
