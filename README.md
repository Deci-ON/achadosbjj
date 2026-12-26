# achadosbjj

Coleta de ofertas (Shopee e Mercado Livre) para canais de achadinhos. Esta fase **coleta, armazena** em Postgres e **expõe** as ofertas por uma API protegida; ainda não publica nos canais.

## Como rodar

O achadosbjj é um **serviço**: um app FastAPI que coleta sozinho a cada 6 horas (laço no `lifespan`, no padrão do `bazaar_sync_loop` do tibiascope) e expõe uma API protegida por token. Sem cron.

```bash
cp .env.example .env     # ML_CLIENT_ID, ML_CLIENT_SECRET, ADMIN_TOKEN, POSTGRES_PASSWORD (descomente); SHOPEE_* quando tiver
docker compose up -d --build
docker compose exec app achados check-ml     # o ML aceita este IP/credencial? (2s, não grava)
```

A primeira coleta começa 30s depois de o serviço subir, e só se a última coleta bem-sucedida for mais velha que o intervalo: reiniciar ou fazer deploy não recoleta à toa. Acompanhe:

```bash
docker compose logs -f app
curl -H "Authorization: Bearer $ADMIN_TOKEN" localhost:8001/api/status
```

### API

Escuta em `127.0.0.1:8001` do host. Tudo em `/api/*` exige `Authorization: Bearer $ADMIN_TOKEN`; sem `ADMIN_TOKEN` no `.env` responde 503 (nunca fica aberto por esquecimento).

| Rota | O que faz |
|---|---|
| `GET /health` | público; confere o banco (usado pelo healthcheck do compose) |
| `GET /api/status` | estado do agendador (líder, rodando, falhas seguidas, próximo horário), produtos por loja, últimas 5 coletas |
| `GET /api/offers` | produtos pela pontuação por histórico: `status` (`offer` padrão, `no_offer`, `learning`, `irrelevant`), `min_score`, `limit`, `source`, `q` (palavras do título), `ready=true` (só as prontas para enviar), `max_age_days`, `min_drop`, `min_history`; cada item traz `id`, `affiliate_url`, `message`, `ready`, `needs_link` e `sent_at`; devolve também as contagens por situação e `ready` / `pending_link` |
| `GET /api/products/{id}` | um produto com veredito, motivos, mensagem para o WhatsApp e histórico de preço (abre também o que não foi visto recentemente) |
| `GET /api/affiliate/pending` | a fila: ofertas do ML sem link, da melhor para a pior, com as URLs a colar no gerador |
| `POST /api/affiliate/links` | salva os links do gerador pareados pela ordem; tudo ou nada |
| `POST /api/products/{id}/sent`, `DELETE …/sent` | marca (ou desfaz) a oferta como enviada |
| `PUT /api/products/{id}/affiliate-link` | guarda (ou, com url vazia, remove) o link de afiliado do produto; 422 se o domínio não for permitido |
| `POST /api/collect` | dispara uma coleta agora, em segundo plano (202). 409 se o agendador está desligado, se este worker não é o líder, ou se já há uma coleta |

A coleta agendada do **Mercado Livre vem desligada** (`COLLECT_ENABLED=false`): desde novembro de 2026 a API responde 403 (`PA_UNAUTHORIZED_RESULT_FROM_POLICIES`) em `/products/{id}/items` para o app, mesmo com as permissões ligadas. A da Shopee segue (`SHOPEE_COLLECT_ENABLED`).

Configuração (`.env`): `COLLECT_ENABLED` (false; só Mercado Livre), `COLLECT_INTERVAL_SECONDS` (21600), `COLLECT_PRESET` (bjj), `COLLECT_STARTUP_DELAY_SECONDS` (30). Falha de coleta repete em 15 min, 30 min... até o intervalo normal, e fica registrada em `collect_runs` (visível em `/api/status`).

### Painel

O mesmo contêiner serve um painel web (React + Vite + Tailwind, código em `frontend/`, compilado no `docker build`) em `http://127.0.0.1:8001/`. Entra-se colando o `ADMIN_TOKEN`.

- **Painel:** estado da coleta, última coleta, produtos por loja, contagem por situação e "Coletar agora".
- **Ofertas:** abas por situação (ofertas, aprendendo, sem oferta, fora do nicho), busca no título, score mínimo, e o botão **Copiar mensagem**: um texto pronto para colar no WhatsApp, com título, preço, quanto está abaixo do preço normal e o link. O "de R$ X" do vendedor **não** entra na mensagem (pode ser inflado); a comparação é com a mediana do nosso histórico.
- **Produto:** gráfico do histórico de preço, os motivos do veredito e a mensagem.

Como a porta só escuta em localhost, na VPS abra um túnel e use o navegador da sua máquina (em `localhost` o botão de copiar funciona; por `http://IP` o navegador bloquearia a área de transferência):

```bash
ssh -L 8001:127.0.0.1:8001 USUARIO@VPS
# depois, no navegador: http://localhost:8001
```

Para mexer no front: `cd frontend && npm install && npm run dev` (porta 5173, com proxy para a API em 8001). `STATIC_DIR` aponta para a pasta compilada (a imagem já define `/app/static`); sem ele o serviço é só API.

### Do "virou oferta" ao "pronta para enviar"

1. **O sistema detecta a oferta** (histórico próprio, ver "O que é oferta de verdade") a cada coleta, sozinho.
2. **Oferta do ML sem link de afiliado e com pontuação suficiente entra na fila** (aviso no painel: "N ofertas aguardam o link"; ver "Corte de pontuação"). A Shopee traz o link pela API e não entra na fila.
3. **Você gera os links de um lote de uma vez** (tela "Gerar links", uma colagem por lote de até 20): o painel monta o lote e copia as URLs, você cola no gerador do ML, copia os links curtos de volta, e o painel mostra a tabela produto ↔ link para você conferir antes de salvar. Com o [ajudante do navegador](helper/README.md) (Tampermonkey) as colagens somem: ele cola as URLs no gerador e devolve os links ao painel, e você só clica em Gerar e em Salvar.
4. **A oferta fica "pronta para enviar"** (aba "Prontas para enviar"), com a mensagem do WhatsApp montada e o link de afiliado dentro.
5. **"Marcar como enviada"** tira a oferta das prontas por 7 dias, a menos que o preço caia mais de 3% desde o envio. "Desfazer" devolve.

**Por que o passo 3 não é automático:** o ML não tem API de link de afiliado, e o gerador do painel chama `POST /affiliate-program/api/v2/affiliates/createLink` junto com **reCAPTCHA Enterprise** e uma verificação de navegador (visto nas requisições da página). Fazer o servidor chamar isso sozinho exigiria contornar detecção de robô, o que não é uma opção (e arriscaria a conta de afiliado). Então a parte sua é uma colagem por lote, não uma por oferta.

Fatos verificados no gerador (conta real, 2026-10-23):

- O gerador aceita várias URLs, uma por linha, e **devolve os links na mesma ordem** (o código de um produto já gerado voltou na posição certa, e o link do outro abriu o produto esperado). O link de um produto é **estável** (mesmo produto, mesmo código). Por isso o pareamento é por posição, e o servidor ainda recusa o lote inteiro se algo não fechar: link inválido, link repetido (sinal de desalinhamento), produto repetido ou inexistente, ou link que já é de outro produto.
- O link curto é `https://meli.la/<código>`, opaco; o completo (`/social/<perfil>?matt_word=…&matt_tool=…&ref=<token>`) leva o produto dentro de um `ref` gerado pelo servidor. **Não dá para montar o link por modelo.**
- O link leva ao seu **Perfil Social** do ML (produto em destaque e botão "Ir para produto"), e **cada link gerado entra na sua lista pública "Minhas recomendações"**. O texto do perfil é o que o comprador vê: vale ajustá-lo em "Editar perfil".
- O limite de URLs por geração no gerador não foi medido; o painel usa lotes de 20.

Só entram links `https` dos domínios do ML e da Shopee (`mercadolivre.com`, `mercadolivre.com.br`, `meli.la`, `shopee.com.br`, `shp.ee`, com subdomínios). Um link guardado vale por produto e **a coleta nunca o apaga**. Pela API: `GET /api/affiliate/pending` (a fila e as URLs), `POST /api/affiliate/links` (o lote), `PUT /api/products/{id}/affiliate-link` (um só), `POST`/`DELETE /api/products/{id}/sent`. Colado à mão por produto também dá, no card "Link de afiliado" da página do produto.

### Corte de pontuação

Gerar link custa um clique seu, então só entra na fila a oferta com pontuação (0 a 100, ver "O que é oferta de verdade") de **`LINK_MIN_SCORE` ou mais (padrão 60)**. A oferta abaixo do corte continua sendo oferta: aparece nas listas, e dá para colar o link à mão na página do produto (aí ela fica pronta). O painel mostra quantas ficaram de fora (`below_cut`). A pontuação é `queda sobre a mediana (até 70 pontos, satura em 40%) + menor preço do período (15) + "de" do vendedor confirmado pelo histórico (10) + profundidade do histórico (até 5)`, então 60 corresponde, na prática, a uma queda de uns 23% (17% se o "de" foi praticado). `LINK_MIN_SCORE=0` enfileira todas as ofertas.

### Tamanhos do mesmo modelo

No catálogo do ML cada tamanho de um kimono é um produto à parte ("... Torah Tamanho A2", "... Preto A3"), com id, anúncio e preço próprios. Na lista, na fila de links e na mensagem eles aparecem como **um modelo só** (mesma loja, mesmo vendedor, mesmo título sem o tamanho; reconhece "Tamanho X" e o código solto no fim, como A0-A6, M0-M6/M00/M000, K0-K6, F0-F6). Na amostra real, 1.024 produtos viraram 684 itens.

- **A pontuação continua por produto:** o preço de um tamanho pode cair sem os outros caírem. O modelo aparece com a situação do melhor tamanho (oferta, depois aprendendo, depois sem oferta; empate pela pontuação e pelo menor preço), e os chips mostram cada tamanho com o próprio preço e situação.
- **Um link vale o modelo inteiro:** a página do ML mostra o seletor de tamanho com os produtos irmãos. O link pode estar guardado em qualquer tamanho, e a fila pede um link por modelo.
- **A mensagem lista os tamanhos em oferta.** Com o mesmo preço: `📏 Tamanhos: A1, A2, A3`. Com preços diferentes: `a partir de R$ X`, `até N% abaixo do preço normal` e o preço de cada tamanho.
- **Marcar como enviada** vale para o modelo, e "Desfazer" funciona a partir de qualquer tamanho. Os títulos que listam vários tamanhos no mesmo anúncio ("A2 E A3") não são agrupados.

### Envio automático ao WhatsApp (opcional)

Sem isto, o fluxo é "Copiar mensagem" e colar. Com o robô (`sender/`, [whatsapp-web.js](https://wwebjs.dev/)), o painel manda a oferta pronta para os grupos que você escolher.

**Leia antes de ligar.** O robô é um WhatsApp Web automatizado, um cliente não oficial: o WhatsApp não permite isso, e o número pode ser **banido**. Use um número **dedicado** (chip ou eSIM novo, nunca o seu pessoal), esquente-o por algumas semanas com conversa normal, e só ponha em grupos de gente que pediu para estar (denúncias de spam derrubam o número). O número do robô tem de estar nos grupos, de preferência como admin.

O que o código faz para reduzir o risco (e não elimina): só envia o que você aprovou com "Enviar aos grupos" (a fila nunca se enche sozinha), intervalo aleatório entre mensagens (`SENDER_MIN/MAX_DELAY_SECONDS`), limite por dia (`SENDER_DAILY_CAP`, cada grupo conta uma) e janela de horário de Brasília, pausa sozinho depois de 3 falhas seguidas, e **confere o preço no ML logo antes de mandar**: cancela se subiu mais de 3% ou se o anúncio sumiu.

**Envio automático (opcional, desligado):** na aba Envio, o interruptor faz o robô enfileirar sozinho as ofertas prontas (ML com link colado e Shopee) com pontuação a partir do corte (padrão 70), uma por modelo, da melhor para a pior, dentro da janela de horário e do limite diário. Um envio cancelado ou que falhou não volta sozinho por 24 h. A conferência de preço antes de sair vale para as duas lojas: ML (preço novo do catálogo) e Shopee (`productOfferV2` por loja e item, o preço de tabela `priceMin`; cancela se subiu mais de 3%, ou se o produto saiu; se a API falhar, não manda e tenta de novo). A API da Shopee não traz Pix nem cupom de loja (a página mostra um preço menor condicional), então as mensagens da Shopee levam a linha "💳 Na página pode ter preço menor no Pix ou com cupom" (`messages.SHOPEE_PRICE_NOTE`); um cupom que você vir na página dá para cadastrar à mão.

**Identificação de publicidade (desligada por padrão):** a mensagem não leva nenhuma linha de identificação. Dá para ligar uma, na primeira linha, com `MESSAGE_AD_LABEL="#publi · link de afiliado"` no `.env`. O guia do CONAR (afiliado com link rastreável é publicidade) e os termos do Mercado Afiliados (item 5.1) pedem essa identificação em primeiro plano, e a Shopee orienta o mesmo: a decisão de ligar é do dono da conta. Cadastre também o canal de WhatsApp como mídia nos dois programas: divulgação em mídia não cadastrada não gera comissão. Os termos do ML falam em evitar "disparo massivo de mensagens" e em robôs, e não ficou claro se o envio automatizado de links se enquadra: vale perguntar ao suporte do Mercado Afiliados.

**Links da Shopee por grupo:** ao enfileirar uma oferta da Shopee, cada grupo recebe um link curto próprio (`generateShortLink` com os sub-ids `wa` e um identificador do grupo). O relatório de conversão da Shopee devolve esse sub-id em `utmContent`, e a aba Envio mostra pedidos e comissão estimada por grupo (`GET /api/sender/performance`, em cache por 15 min: a API só deixa repetir o período a cada 30 s e guarda 3 meses). Se a Shopee falhar ao gerar o link, a mensagem sai com o link comum. Teste na VPS com `docker compose exec app achados check-shopee --short-link` (cria um link de verdade na sua conta). O formato exato do `utmContent` não está na documentação: o parser aceita qualquer separador, mas confirme com a primeira venda real. O Mercado Livre não tem isso: o link vem do gerador, e dá para separar por etiqueta (limite de 100, sem exclusão), então só por tipo de grupo.

Ligar na VPS:

```bash
# no .env: COMPOSE_PROFILES=sender, SENDER_URL=http://sender:3000, SENDER_TOKEN=<token novo>
./deploy.sh                      # sobe também o contêiner `sender` (limitado a 768 MB e 0,75 CPU)
docker compose logs -f sender    # confira que subiu
```

Depois, no painel, aba **Envio**: leia o QR code com o WhatsApp do número do robô, escolha os grupos e use "Enviar aos grupos" nas ofertas prontas. A sessão fica no volume `senderdata` (reiniciar não pede QR de novo). O `sender` não publica porta: só o `app` fala com ele. Se o número for banido, tire o `COMPOSE_PROFILES=sender` e volte ao copiar e colar.

**Motor alternativo (Baileys).** `SENDER_ENGINE=baileys` no `.env` troca o whatsapp-web.js + Chromium (~900 MB no pico) pelo [Baileys](https://github.com/WhiskeySockets/Baileys), que fala o protocolo do WhatsApp direto por WebSocket (~100 MB, sem navegador). Mesmo contrato, mesmo painel, mesma regra de parada (`/data/halted.json`). Com `SENDER_PAIRING_PHONE=55DDDNUMERO` o pareamento é por **código** (aparece na aba Envio; no celular: Aparelhos conectados → Conectar com número de telefone) em vez de QR. Reconexão: o 515 logo após o pareamento é normal (reabre, até 3 vezes); sessão válida que cai por rede reconecta até 3 vezes em 15 min; `LOGOUT`/outro aparelho assumiu para com marcador (e no `LOGOUT` apaga a sessão local). **Experimento, sem garantia:** o `LOGOUT` que derrubou o whatsapp-web.js veio do servidor do WhatsApp, e a causa mais provável é o IP de datacenter da VPS e/ou o número novo, que trocar de biblioteca não muda; o Baileys também pode ser banido. A biblioteca está em versão candidata (7.0.0-rc14), fixada.

**Rodar no seu PC (IP residencial).** O robô não precisa ser um contêiner: `cd sender && npm install && SENDER_TOKEN=... SENDER_ENGINE=baileys SENDER_PAIRING_PHONE=55... SENDER_DATA_DIR=./dados HOST=<ip privado> node index.js`. O `app` na VPS precisa alcançá-lo (`SENDER_URL=http://<ip>:3000`): a VPS não enxerga um PC atrás do roteador, então use uma rede privada (Tailscale nos dois, `HOST` = o IP do Tailscale do PC) e nunca exponha a porta à internet; o `SENDER_TOKEN` é a única barreira. O PC precisa ficar ligado e acordado.

**O robô nunca se reconecta sozinho.** Qualquer desconexão (`LOGOUT`, conflito, falha de login, erro antes de conectar) deixa o robô em `PARADO` e grava `/data/halted.json`: nem um reinício do contêiner reabre o WhatsApp, porque cada pareamento ou reconexão que falha parece, para o WhatsApp, um aparelho ligando e desligando em ciclo (foi o que bloqueou o primeiro número). QR que ninguém leu em ~4 min também para o robô, mas sem marcador. Para tentar de novo, só quando você decidir: `docker compose exec sender rm -f /data/halted.json && docker compose restart sender`. Primeira conexão: tire os aparelhos antigos de Aparelhos conectados no celular, suba o `sender`, leia o QR **uma vez** e não mexa por 10 minutos; comece com `SENDER_DAILY_CAP=5` e o envio automático desligado.

O Chromium do robô usa memória e CPU: meça com `docker stats` antes de deixar ligado (a VPS divide recursos com o tibiascope).

### CLI (continua disponível)

```bash
docker compose exec app achados offers                    # o que está em oferta de verdade
docker compose exec app achados stats
docker compose exec app achados collect mercadolivre --preset bjj     # coleta manual, fora do agendamento
docker compose exec app achados collect shopee -k "kimono bjj" --pages 2
docker compose exec db psql -U achados -c "select title, price from products order by last_seen_at desc limit 10"
```

Sem Docker, com um Postgres seu (aponte `DATABASE_URL` no `.env`):

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/achados check-ml
.venv/bin/uvicorn achados.service:create_app --factory --port 8001
```

### Deploy no servidor

```bash
git clone https://github.com/Deci-ON/achadosbjj.git ~/achadosbjj && cd ~/achadosbjj
cp .env.example .env && nano .env      # edite no servidor; não passe o secret por chat
./deploy.sh                            # git pull + build + up + espera ficar saudável
```

Para atualizar depois, `./deploy.sh` (reconstrói a imagem, o que `docker compose run` sozinho não faz). O banco não publica porta no host, então não conflita com outro Postgres do servidor. Se houver uma coleta em andamento no `docker compose stop`, o processo pode demorar a sair; se o prazo de 20s estourar, o Docker mata o contêiner, e o próximo start fecha a coleta interrompida como erro (a coleta nova só começa quando vencer o intervalo).

Testes (só os de storage precisam de um Postgres com o banco `achados_test`; os demais usam SQLite em memória):

```bash
.venv/bin/python -m pytest
```

## Modelo de dados

- `products`: um registro por `(source, external_id)`, com o estado atual da oferta e o JSON bruto da loja.
- `price_snapshots`: histórico, com uma linha na primeira coleta e outra a cada mudança de preço.
- `collect_runs`: uma linha por execução, com contagem de itens e erro, se houver.

As tabelas são criadas com `create_all`. Quando o esquema estabilizar, vale adotar Alembic.

## O que é oferta de verdade

`achados offers` lista o que está em oferta pelo **nosso histórico de preços**, não pelo "de R$ X" do vendedor (que ele mesmo define e pode inflar). Regras em `src/achados/scoring.py`:

- **Referência:** mediana, ponderada pelo tempo, do preço nos últimos 30 dias (o preço vale até a próxima mudança, já que `price_snapshots` só grava mudanças).
- **Oferta (`offer`):** preço pelo menos 15% abaixo da mediana **e** no menor valor do período. Um preço baixo há semanas é só o preço normal do item.
- **Aprendendo (`learning`):** menos de 7 dias de histórico; o desconto do vendedor aparece como "não verificado". Por isso a coleta precisa rodar várias vezes (ex.: a cada poucas horas) antes de a lista ser confiável.
- **"De" inflado:** se o preço original declarado nunca foi praticado no histórico, a oferta perde pontos e o motivo aparece.
- **Nicho (`irrelevant`):** regras BJJ (`BJJ_RULES`). O título precisa citar jiu-jitsu, BJJ, rash guard ou no-gi; "kimono" ou "judô" sozinhos não bastam, e a categoria do ML não é atalho, porque `MLB-MARTIAL_ARTS_UNIFORMS` mistura jiu-jitsu, judô, caratê e taekwondo (medido: 135 de 361 produtos, 37%, eram de outros esportes). Títulos multiuso como "Jiu-Jitsu / Judô / Caratê" passam. Exclusões: caneca, chaveiro, infantil de proteção solar, decoração, taekwondo/dobok etc.; categorias `MLB-MUGS` e `MLB-BABY_SWIMWEAR` barradas. Ajuste a lista conforme aparecerem falsos positivos.
- **Tatame:** entra no ML (domínio `MLB-BABY_PLAY_AND_FOAM_MATS`, que mistura tatame de luta, de bebê, didático e de ginástica) e na Shopee, com as palavras "tatame jiu jitsu", "tatame bjj", "tatame eva jiu jitsu" (ML) e "tatame jiu jitsu", "tatame luta" (Shopee). A regra de nicho só aceita "tatame" junto de jiu jitsu, luta, "jiu", artes marciais ou dojo (`NicheRules.combos`); no ML o título passa por essa regra antes de consultar as ofertas (medido em 2026-11-14: de 148 tatames do domínio, 12 passam). Tatame de bebê, didático, pilates e ginástica sem contexto de luta ficam de fora.
- **Score 0-100:** queda real sobre a mediana (até 70), menor preço do período (15), "de" confirmado (10), profundidade do histórico (5); "de" inflado tira 20.

Limite atual: a API do ML com token `client_credentials` só enxerga produtos de catálogo, e a maioria dos kimonos de BJJ é anúncio comum fora dele (ver "Estado das fontes"). Os limiares são configuráveis (`--min-drop`, `--min-history`, `--max-age-days`, `--any-niche`).

## Estado das fontes

| Fonte | Como coleta | Validado contra a loja real? |
|---|---|---|
| Shopee | API GraphQL de afiliados (`productOfferV2`), com assinatura SHA256; agendada a cada 6 h (`SHOPEE_COLLECT_*`) quando `SHOPEE_APP_ID` e `SHOPEE_SECRET` existem; `achados check-shopee` testa sem gravar | **Sim, em parte.** Em 2026-11-12 `check-shopee` devolveu 5 produtos reais com comissão (3%) e `offerLink`; a coleta completa e o histórico de preço ainda não foram observados |
| Mercado Livre (`collect mercadolivre`) | API oficial, fluxo `client_credentials`: `/highlights` (mais vendidos por categoria) + `/products/{id}` + `/products/{id}/items` | **Sim**, com o token real; os testes usam respostas reais em `tests/fixtures/ml_*.json` |
| Mercado Livre (`collect mercadolivre-html`) | HTML da listagem (`/ofertas`), cards `poly-card` | **Não.** O ML exige login (`account-verification`) até no navegador; o parser foi escrito contra uma fixture feita à mão |

Mercado Livre pela API: precisa de `ML_CLIENT_ID` e `ML_CLIENT_SECRET` (app criado em developers.mercadolivre.com.br/devcenter). Limites vistos com esse app (também com token de usuário): `/sites/MLB/search`, `/items/{id}`, `/user-products/*` e `/seller-promotions` respondem 403, então não há busca de anúncios nem título/foto por anúncio. O que abre: `/highlights` (mais vendidos por categoria), `/products/search` (catálogo, 50 por página), `/products/{id}` e `/products/{id}/items` (ofertas ativas do produto). A API responde 429 se chamada rápido; o cliente espera (3s, 10s, 30s ou o `Retry-After`) e tenta de novo.

O item acompanhado é o **produto de catálogo** (`external_id = product:MLB123`), com o **menor preço novo** entre os vendedores. Assim o histórico não quebra quando o vendedor mais barato muda, e a queda desse preço é o sinal de oferta usado por `achados offers`. O link aponta para o anúncio mais barato do momento. O `original_price` do vendedor é guardado, mas não é confiável (ver "O que é oferta de verdade").

`--preset bjj` combina três fontes de produtos de catálogo, sempre filtrando os domínios `MLB-MARTIAL_ARTS_UNIFORMS` e `MLB-MARTIAL_ARTS_BELTS`: (1) os destaques das categorias Kimonos (MLB47731) e Faixas (MLB277803); (2) 21 palavras-chave fixas (`BJJ_KEYWORDS`, as de maior rendimento num experimento; fica de fora "kimono judo", que traz judô, e luvas e protetor bucal, que são MMA); (3) até 30 palavras novas por coleta descobertas em `/trends/MLB/{categoria}` (o que mais se busca; traz marcas como kingz, vouk, yamarashi, shoyoroll), filtradas por `discover_keywords`. Cada busca pagina até 3 páginas de 50: o ML só aceita `offset + limit <= 150`, e um 400 depois da primeira página encerra só aquela palavra. `--no-trends` desliga a descoberta.

**Cache de produtos sem oferta** (`empty_catalog_products`): ~60% dos candidatos respondem 404 em `/items` e eram reconsultados a cada coleta. Agora ficam 24h no cache. Medido em 2026-10-23 num banco limpo: coleta 1 (cache vazio) **20 min**, 1.024 produtos com oferta, 1.533 sem oferta; coleta 2 (cache cheio) **7 min**, mesmos 1.024 produtos, 0 novos. Desses 1.024, **812 passam na regra de nicho** (os outros 212 são judô, caratê, taekwondo e acessórios, descartados na pontuação), e 62% dos 812 têm um único vendedor, então o histórico próprio segue sendo o sinal principal. Com 7 min por coleta, de 3 em 3 horas é tranquilo; de hora em hora ocuparia ~12% do tempo da VPS. Rash guards e bermudas caem em categorias genéricas (`MLB-SPORT_T_SHIRTS`, `MLB-SHORTS`) sem produtos de catálogo úteis, então não entram. Combine `-k`, `--domain` e `--search-pages` para outros nichos.

Shopee: rode a coleta com credenciais reais antes de confiar nos dados.
