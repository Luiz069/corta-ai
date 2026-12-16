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

## Colocar online (Render, um serviço só)

O jeito mais simples: **um serviço no Render serve o site e o backend
juntos** — o `app.py` entrega a página em `/` e a API em `/api`, na
mesma origem, então não precisa configurar nada no site.

1. No [Render](https://dashboard.render.com), clique em
   **New > Blueprint**.
2. Conecte este repositório (`Luiz069/corta-ai`) e clique em **Apply**.
   O `render.yaml` já define o serviço Docker no plano gratuito.
3. Quando o deploy terminar, abra o endereço do serviço
   (ex.: `https://corta-ai.onrender.com`) — esse é o site funcionando.

Alternativa com duas peças: site na Vercel (importe o repositório sem
build; o `vercel.json` aponta a saída para `public/`) + backend no
Render/Railway/Fly/VPS com o `Dockerfile`. Nesse caso, abra o site na
Vercel, clique em **Configurar servidor** e informe o endereço do
backend. Baixar e cortar vídeo leva minutos e usa FFmpeg, o que não
cabe nas funções serverless da Vercel — por isso o backend fica fora.

```bash
docker build -t corta-ai .
docker run -p 8765:8765 corta-ai
```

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
