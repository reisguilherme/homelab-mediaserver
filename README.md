# homelab-mediaserver (Spoke 1)

Stack nativa de streaming e automação de mídia para o cluster **K3s + FluxCD** no namespace `spoke-mediaserver`.

> [!NOTE]
> O estado anterior ao refactor (`5854e0b`) foi preservado na branch/tag `archive/legacy-2026-11`. A branch `main` contém apenas a stack Kubernetes declarativa limpa e o build reproduzível do tema Abyss.

## Componentes

| Serviço | Papel | Acesso / Storage |
|---|---|---|
| `jellyfin` | Player de mídia com tema Abyss + Intel QuickSync (`/dev/dri`) | `jellyfin.greis.dev.br` + LAN `:8096` \| `/data/media` (**RO**) + `/transcode` NVMe |
| `seerr` | Portal de pedidos e descoberta | `jellyseerr.greis.dev.br` / `seerr.greis.dev.br` \| SSD PVC (`local-path`) |
| `radarr` / `sonarr` | Automação de filmes e séries | `radarr.greis.dev.br` / `sonarr.greis.dev.br` (SSO Hub) \| `/data` (**RW**) |
| `prowlarr` / `byparr` | Indexadores e resolução de desafios Cloudflare | `prowlarr.greis.dev.br` (SSO Hub) / interno `:8191` |
| `bazarr` | Gerenciamento nativo de legendas | `bazarr.greis.dev.br` (SSO Hub) \| `/data` (**RW**) |
| `qbittorrent` | Cliente BitTorrent preservando seeding e hardlinks | `qbittorrent.greis.dev.br` (SSO Hub) \| `/data` (**RW**) + porta `6881` |
| `recyclarr` | CronJob de perfis Trash Guides (1080p + Dual-Áudio/PT-BR) | ConfigMap sincronizado via GitOps |
| `arr-mcp` | Ponte MCP para `spoke-hermes` (escrita c/ confirmação) e `spoke-dashboard` (leitura) | Interno ClusterIP `:6060` + `media-mcp.greis.dev.br` (SSO Hub) |

## Validação e publicação do Jellyfin

```bash
node scripts/validate.mjs
python3 docker/jellyfin-abyss/prepare.py --check
node docker/jellyfin-abyss/test-defaults.mjs
node docker/jellyfin-abyss/test-runtime.mjs docker/jellyfin-abyss/runtime
```

O [workflow do Abyss](.github/workflows/jellyfin-abyss.yml) valida o tema e constrói a imagem nos PRs que modificam o build. Na `main`, publica em `ghcr.io/reisguilherme/homeserver-jellyfin-abyss` e atualiza juntos os dois digests do [Deployment](kubernetes/apps/jellyfin.yaml). O Flux aplica o commit. O pacote permite pull anônimo. Se a visibilidade mudar, provisionar um Secret de leitura via SOPS no namespace antes de promover outro digest.

Ao atualizar a base, revisar o HTML upstream e os pontos de injeção e sincronizar o digest e o SHA-256 do índice no Dockerfile e no [manifesto do tema](docker/jellyfin-abyss/manifest.json). Se a validação falhar, a promoção fica bloqueada.
