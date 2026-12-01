# Repost Instagram → TikTok — Central de Músicos

Todo domingo, por volta das 8h20 (horário de Brasília), o GitHub Actions faz o seguinte, de graça:

1. Pega pela API oficial do Instagram os Reels do @centraldemusicos que ainda não foram repostados, do mais novo para o mais antigo.
2. Edita os 3 próximos no formato TikTok: 1080x1920, os últimos ~25 segundos do Reel, texto de abertura tirado da legenda, "Tudo ao vivo" e a chamada final "Quer música ao vivo no seu casamento? · Central de Músicos · Link na bio", com o volume ajustado para -14 LUFS.
3. Manda os vídeos e as legendas prontas no Telegram. Você confere e posta no TikTok pelo celular.

O progresso fica em `state.json`: são os Reels já enviados. Para reenviar um Reel, apague a linha dele nesse arquivo.

## Configuração (uma vez só)

Em **Settings → Secrets and variables → Actions → New repository secret**, crie:

| Secret | O que é |
|---|---|
| `TELEGRAM_BOT_TOKEN` | Token do bot criado no @BotFather. Depois de criar o bot, mande qualquer mensagem para ele: é assim que o script descobre para onde enviar. |
| `IG_TOKEN` | Token da "API do Instagram com login do Instagram" (Meta for Developers), gerado para a conta @centraldemusicos. |
| `TOKEN_KEY` | Qualquer senha longa. Ela protege o token renovado que fica salvo no repositório. |
| `TELEGRAM_CHAT_ID` | Opcional. Se ficar vazio, o script usa a conversa que mandou mensagem ao bot. |

O token do Instagram vale 60 dias e é renovado sozinho a cada execução. Se a automação ficar mais de 60 dias sem rodar, gere um novo token e atualize `IG_TOKEN`.

## Rodar na hora

Abra **Actions → Repost Instagram -> TikTok → Run workflow**. Dá para escolher a quantidade de vídeos.

## Ajustes rápidos

Os textos fixos (hashtags, "Tudo ao vivo" e a chamada final) ficam no topo do `repost.py`.
