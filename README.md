# homelab-mediaserver (Spoke 1)

Stack nativa de streaming e automação de mídia para o cluster **K3s + FluxCD** no namespace `spoke-mediaserver`.

> [!NOTE]
> O estado anterior ao refactor (`5854e0b`) foi preservado na branch/tag `archive/legacy-2026-11`. A branch `main` contém apenas a stack Kubernetes declarativa limpa e o build reproduzível do tema Abyss.

## Componentes

| Serviço | Papel | Acesso / Storage |
|---|---|---|
| `jellyfin` | Player de mídia com tema Abyss + Intel QuickSync (`/dev/dri`) | `jellyfin.greis.dev.br` + LAN `:8096` \| `/data/media` (**RO**) + `/transcode` NVMe |
| `seerr` | Portal de pedidos e descoberta | `jellyseerr.greis.dev.br` / `seerr.greis.dev.br` \| SSD PVC (`local-path`) |
| `radarr` / `sonarr` | Automação de filmes e séries | `radarr.greis.dev.br` / `sonarr.greis.dev.br` (Forms) \| `/data` (**RW**) |
| `prowlarr` / `byparr` | Indexadores e resolução de desafios Cloudflare | `prowlarr.greis.dev.br` (Forms) / interno `:8191` |
| `bazarr` | Gerenciamento nativo de legendas | `bazarr.greis.dev.br` (formulário) \| `/data` (**RW**) |
| `qbittorrent` | Cliente BitTorrent preservando seeding e hardlinks | `qbittorrent.greis.dev.br` (WebUI) \| `/data` (**RW**) + porta `6881` |
| `recyclarr` | CronJob de perfis Trash Guides (1080p + Dual-Áudio/PT-BR) | ConfigMap sincronizado via GitOps |
| `arr-mcp` | Ponte MCP para `spoke-hermes` (escrita c/ confirmação) e `spoke-dashboard` (leitura) | Interno ClusterIP `:6060` + `media-mcp.greis.dev.br` (login nativo) |

## Login nativo e rotação

O Hub restringe os domínios HTTPS à rede privada com `private-network-only` e aplica `security-headers`. Para Radarr, Sonarr, Prowlarr, Bazarr, qBittorrent e arr-mcp, o Ingress do spoke exige a origem da VM 100 com `hub-only` e preserva o esquema HTTPS com `native-https`.

Cada aplicação autentica a conta existente `root`. O proprietário do Seerr usa o login Jellyfin vinculado ao mesmo ID. O Bazarr lê o hash Werkzeug do Secret. O arr-mcp mantém tokens MCP distintos das credenciais da interface.

Para rotacionar, publique primeiro a revisão cifrada de `mediaserver-secrets` com as chaves de API preservadas. No controlador, use a cópia revisada de `main` deste spoke e o inventário da plataforma. Informe como `previous_revision` o SHA completo da revisão anterior, que continha a credencial em vigor. Execute primeiro com `--check`, depois sem esse parâmetro.

```bash
ANSIBLE_PIPELINING=true ansible-playbook -i ../homelab-platform/infrastructure/ansible/inventory/hosts.yml ansible/native-root.yml -e previous_revision="$PREVIOUS_REVISION" --check
```

O playbook usa as APIs da VM 200, sem reiniciar qBittorrent ou tocar em torrents. Confira o conjunto de hashes e a contagem de arquivos ausentes. Teste os clientes de download do Radarr e do Sonarr, o administrador do Jellyfin e o proprietário do Seerr. Confirme a revisão de `spoke-mediaserver-secrets` no Flux antes de publicar a revisão dos pods que consomem os novos valores.

Radarr, Sonarr e Prowlarr usam Forms obrigatório. O initContainer reconcilia somente o hash e o salt da única conta `root` no SQLite existente. Ele interrompe a inicialização em caso de formato inesperado. No Sonarr 4.0.20, [ativar o sinalizador legado força Basic](https://github.com/Sonarr/Sonarr/blob/v4.0.20.3014/src/NzbDrone.Core/Configuration/ConfigFileProvider.cs#L188-L207). Por isso, o Sonarr usa `METHOD=Forms`, `REQUIRED=Enabled` e desativa o override legado.

## Validação e publicação do Jellyfin

```bash
node scripts/validate.mjs
python3 -IB -m unittest discover -s scripts -p test_arr_auth.py
python3 docker/jellyfin-abyss/prepare.py --check
node docker/jellyfin-abyss/test-defaults.mjs
node docker/jellyfin-abyss/test-runtime.mjs docker/jellyfin-abyss/runtime
```

O [workflow do Abyss](.github/workflows/jellyfin-abyss.yml) valida o tema e constrói a imagem nos PRs que modificam o build. Na `main`, publica em `ghcr.io/reisguilherme/homeserver-jellyfin-abyss` e atualiza juntos os dois digests do [Deployment](kubernetes/apps/jellyfin.yaml). O Flux aplica o commit. O pacote permite pull anônimo. Se a visibilidade mudar, provisionar um Secret de leitura via SOPS no namespace antes de promover outro digest.

Ao atualizar a base, revisar o HTML upstream e os pontos de injeção e sincronizar o digest e o SHA-256 do índice no Dockerfile e no [manifesto do tema](docker/jellyfin-abyss/manifest.json). Se a validação falhar, a promoção fica bloqueada.
