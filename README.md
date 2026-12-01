# Repost Instagram → TikTok — Central de Músicos

Todo domingo às 7h20 (horário de Brasília), o GitHub Actions faz isto de graça:

1. Pega pela API oficial do Instagram os Reels do @centraldemusicos que ainda não foram repostados, do mais novo para o mais antigo.
2. Edita os 3 próximos no formato TikTok: 1080x1920, os últimos ~25 segundos do Reel, um texto de abertura tirado da legenda, "Tudo ao vivo" e a chamada final "Quer música ao vivo no seu casamento? · Central de Músicos · Link na bio". O volume sai em -14 LUFS.
3. Publica os vídeos numa release `lote-AAAAMMDD-HHMM` e grava a lista do lote em `ultimo_lote.json`.

Às 8h33, uma tarefa agendada do Claude lê o `ultimo_lote.json`, sobe os vídeos no vidIQ (0 créditos) e monta os rascunhos no TikTok. Ela só publica cada vídeo depois que o Abner aprovar.

O progresso fica em `state.json`. Para reenviar um Reel, apague a linha dele nesse arquivo.

## Configuração (uma vez só)

Em **Settings → Secrets and variables → Actions → New repository secret**, crie:

| Secret | O que é |
|---|---|
| `IG_TOKEN` | Token do usuário do sistema do Business Manager (expiração "Nunca"; permissões instagram_basic, pages_show_list, pages_read_engagement) ou token da "API do Instagram com login do Instagram" |
| `TOKEN_KEY` | Só para token do Instagram (que vence em 60 dias): senha longa que protege o token renovado salvo em `ig_token.enc` |

O token do Instagram vale 60 dias e é renovado sozinho a cada execução. Se a automação ficar mais de 60 dias sem rodar, gere um novo token e atualize `IG_TOKEN`.

## Rodar na hora

Abra **Actions → Repost Instagram -> TikTok → Run workflow**. Dá para escolher a quantidade de vídeos.

## Ajustes rápidos

Os textos fixos (hashtags, "Tudo ao vivo" e a chamada final) ficam no topo do `repost.py`.
