# Estabilidade dos serviços de mídia

## Seerr

As probes consultam `/api/v1/status?checkUpdateAvailable=false`. O [handler da versão 3.5.0](https://github.com/seerr-team/seerr/blob/v3.5.0/server/routes/index.ts#L48-L98) permite omitir a checagem de versões na requisição de saúde. O endpoint continua testando a aplicação HTTP. A configuração de atualização da interface permanece independente.

| Probe | Período | Timeout | Falhas consecutivas | Efeito |
|---|---:|---:|---:|---|
| Readiness | 15 s | 5 s | 2 | Retira o pod do tráfego enquanto estiver indisponível |
| Liveness | 20 s | 5 s | 4 | Reinicia o contêiner se a falha persistir |

Em caso de travamento com expiração do timeout, a partir da primeira tentativa falha o kubelet demora cerca de 20 s até marcar indisponibilidade e 65 s até iniciar a recuperação, sem contar encerramento e partida. A fase do relógio das probes pode acrescentar até um período desde o início do travamento. Para a [semântica das probes](https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/), comparar `prober_probe_total` por UID do pod, tipo e resultado. Registrar separadamente falhas de nó e de aplicação.

## Byparr

Cada requisição ao navegador na versão 3.0.4 cria seu [próprio contexto do Firefox](https://github.com/ThePhaseless/Byparr/blob/v3.0.4/src/utils.py#L72-L104). A rota [`/health`](https://github.com/ThePhaseless/Byparr/blob/v3.0.4/src/endpoints.py#L30-L58) também inicia um navegador e consulta um serviço externo. Preservar as probes TCP e verificar a função completa separadamente, com carga controlada.

O orçamento de 1.664 MiB inclui a memória usada pelo tmpfs de `/dev/shm`, limitado a 512 MiB. A reserva é de 512 MiB.

O kernel pode matar apenas um processo filho sem incrementar os reinícios do pod. Comparar `memory.events` (principalmente `oom_kill`), `memory.peak`, `memory.stat`, o UID do pod e o journal do kernel. Distinguir instâncias de Firefox de processos auxiliares. Diante de recorrência com solicitações sobrepostas, verificar agendamentos simultâneos na origem antes de aumentar a reserva ou o limite. A imagem atual não fornece um ajuste nativo de concorrência no seu ponto de entrada.

## Memória do Jellyfin e do namespace

O [Jellyfin](../kubernetes/apps/jellyfin.yaml) solicita 1 GiB e tem limite de 3.328 MiB. Para reavaliar o limite, alinhar por horário as amostras de `node_memory_MemAvailable_bytes` da VM 200 e de `container_memory_working_set_bytes` do Jellyfin. Somar as duas séries e subtrair o limite proposto para estimar a margem se o Jellyfin ocupar todo o orçamento. Conferir o p05 e o mínimo dessa margem, além de pressão de memória e eventos de OOM. O cálculo é uma estimativa porque o working set pode incluir cache recuperável.

| Orçamento do namespace | Solicitações | Limites |
|---|---:|---:|
| Serviços e plugin Intel | 3.245 MiB | 9.971 MiB |
| Um Job do Recyclarr | 128 MiB | 256 MiB |
| Total com o Job | 3.373 MiB | 10.227 MiB |
| [Quota](../kubernetes/base/namespace.yaml) | 4 GiB | 11 GiB |
| Disponível na quota com o Job | 723 MiB | 1.037 MiB |

Recalcular a soma antes de alterar limites ou permitir sobreposição de pods. A quota não representa memória física garantida.

## Jellyfin e SQLite

O [código 5 do SQLite](https://www.sqlite.org/rescode.html#busy) indica contenção entre conexões. A configuração efetiva é `LockingBehavior=Optimistic`. A correlação entre `GET /Items` e o [scan de recém-adicionados do Seerr](https://github.com/seerr-team/seerr/blob/v3.5.0/server/job/schedule.ts#L106-L123) torna a leitura concorrente uma hipótese prioritária. A consulta que falhou não identifica o detentor do bloqueio.

1. Normalizar os horários para UTC, agrupar as exceções repetidas por requisição ou minuto e medir quantas execuções do scan falharam. Contar as linhas de uma pilha como eventos independentes superestima a frequência.
2. Conferir `Jellyfin Recently Added Scan` e erros do cliente Seerr no mesmo intervalo. Cruzar com varreduras de biblioteca, importações, tarefas de manutenção e resets de I/O no host. Separar timeouts de comandos de falhas em `Open`, `Deactivate` ou devolução de conexões ao pool.
3. Após estabilizar o armazenamento, comparar uma semana de erros por scan concluído. Se persistirem, isolar uma variável em cada teste revisado, começando pela defasagem do scan de recentes em relação às outras rotinas. Validar o mecanismo de configuração suportado pela versão antes de mudar a agenda.
4. Preservar o banco e os arquivos de WAL. Evitar alterações de timeout, pragmas, limpeza de arquivos de lock ou manutenção com o serviço em uso sem identificar a operação bloqueante.

## Legendas e janela do backup

O Jellyfin armazena a agenda do plugin **Subtitle Extract** no volume de configuração. Em **Scheduled Tasks → Extract Subtitles**, o gatilho diário começa às 00h30 em `America/Sao_Paulo` e limita a execução a três horas. A janela termina às 03h30, trinta minutos antes do backup. Após uma restauração, conferir `Key=ExtractSubtitles` em `GET /ScheduledTasks` e o gatilho `DailyTrigger` com `TimeOfDayTicks=18000000000` e `MaxRuntimeTicks=108000000000`. Manter a mídia somente leitura e interromper as próximas extrações se o espaço livre em `/config` cair abaixo de 30 GB.

No Bazarr, o [Deployment](../kubernetes/apps/bazarr.yaml) define os horários locais dos dois **Disk Scans** diários. Em `GET /api/system/tasks`, conferir `movies_full_scan_subtitles` às 06h e `series_full_scan_subtitles` às 07h, após a janela do backup das 04h.

Delimitar os itens pendentes antes de reindexar. O **Disk Scan** pode descobrir novas pendências. Acompanhar a fila em `GET /api/system/jobs` e conferir a conclusão dos índices de filmes e episódios antes das buscas. Para limitar as buscas a um lote, solicitar somente a faixa ausente de cada item em `PATCH /api/movies/subtitles` ou `PATCH /api/episodes/subtitles`. Preservar o histórico de tentativas e a pesquisa adaptativa.

Separar as buscas da ressincronização manual dos arquivos antigos e da extração noturna. Para cada SRT do piloto, confirmar o score abaixo de 96% no histórico, a correspondência com o arquivo de vídeo e a presença de uma faixa de texto de referência. Usar `PATCH /api/subtitles` com `action=sync` e esperar o fim da tarefa antes da próxima. O código HTTP 204 confirma o enfileiramento. Verificar o registro de sincronização no histórico, o deslocamento, o número de entradas e a preservação do texto. Se o `ffsubsync` rejeitar o alinhamento, manter o arquivo original. A cada lote, conferir `oom_kill` no cgroup do Bazarr e os estados dos torrents.

## qBittorrent e o disco de mídia

Medir `iostat -x` e `pidstat -d` na mesma janela que o estado da [Web API](https://github.com/qbittorrent/qBittorrent/wiki/WebUI-API-%28qBittorrent-5.0%29). Confrontar as taxas de gravação e leitura, fila de I/O, tempo em fila, conexões, downloads ativos e estados de checagem. A ocupação do dispositivo sozinha não determina a causa. Não incluir nomes, caminhos, cookies ou hashes individuais nos relatórios.

**Teste proposto para aprovação.** Reduzir apenas `max_active_downloads` de 25 para 8 em uma janela comparável de pelo menos 15 minutos. Preservar os limites de uploads e torrents ativos em `-1`, slots, conexões, cache automático, `async_io_threads`, caminhos e hardlinks. Manter o cliente em execução. O teste pode colocar downloads excedentes na fila.

Antes e depois, comparar os hashes dos torrents já completos em ambiente privado, o filtro `seeding` incluindo `stalledUP`, `missingFiles`, erros, taxa de transferência e tempo de espera do disco. Interromper e reverter o parâmetro se surgirem arquivos ausentes, perda de seeds, erros ou prejuízo inaceitável à fila. Se a pressão persistir, avaliar isoladamente um limite de download. Evitar recheck global ou reinício como parte dessa medição.
