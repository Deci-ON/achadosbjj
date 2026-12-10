from datetime import timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from achados.models import PriceSnapshot, Product
from achados.video import build_script, commission_pct, estimated_commission, hashtags, short_title, shop_url
from tests.test_service import AUTH, NOW, make_app


# --- funções puras --------------------------------------------------------


def test_comissao_vem_como_fracao_e_vira_percentual():
    assert commission_pct(Decimal("0.0825")) == 8.25
    assert commission_pct(None) is None


def test_comissao_estimada_e_preco_vezes_taxa():
    assert estimated_commission(Decimal("200"), Decimal("0.0825")) == 16.5
    assert estimated_commission(Decimal("52.89"), Decimal("0.25")) == 13.22  # 13,2225 -> 13,22
    assert estimated_commission(Decimal("100"), None) is None


def test_titulo_curto_corta_em_palavra_inteira():
    title = "Kimono Jiu Jitsu Koral Trançado Adulto Branco Reforçado Resistente Pro 2026"
    short = short_title(title)
    assert len(short) <= 60 and title.startswith(short) and not short.endswith(" ")
    assert short_title("Kimono Koral") == "Kimono Koral"


def test_hashtags_so_do_que_o_titulo_diz():
    assert hashtags("Kimono Jiu Jitsu Koral") == ["#jiujitsu", "#bjj", "#kimono"]
    assert hashtags("Faixa Jiu-Jitsu Adulto") == ["#jiujitsu", "#bjj", "#faixabjj"]
    assert hashtags("Produto qualquer") == ["#jiujitsu", "#bjj"]


PALAVRAS_DE_VITRINE = ("preço", "preco", "r$", "%", "avalia", "nota", "estrela", "vendid", "desconto", "oferta", "barat")


def test_fala_e_legenda_nao_falam_de_preco_nem_de_avaliacao_nem_levam_numero():
    """O vídeo é feito pelo dono da conta e vale em qualquer dia: nada de vitrine na fala nem na legenda."""
    for title in ("Kimono Koral Trançado", "Faixa Jiu-Jitsu Adulto", "Rashguard Manga Longa"):
        script = build_script(title=title)
        for text in (script.narration, script.caption):
            assert not any(ch.isdigit() for ch in text), text
            assert not any(word in text.lower() for word in PALAVRAS_DE_VITRINE), text


def test_roteiro_vai_do_gancho_ao_convite_para_comprar():
    script = build_script(title="Kimono Koral Trançado")
    assert "Kimono Koral Trançado" in script.hook
    assert script.points == ["Olha ele de perto.", "Já imagina ele na sua mochila no próximo treino."]
    assert script.closing == "Toque no produto marcado aqui no vídeo e garanta o seu."
    assert script.narration == " ".join([script.hook, *script.points, script.closing])


def test_legenda_e_texto_de_post_e_nao_repete_a_fala():
    script = build_script(title="Kimono Koral Trançado")
    assert script.caption.startswith("🥋 Kimono Koral Trançado\n\nToque no produto marcado no vídeo e garanta o seu.")
    assert "Comenta" in script.caption and "Comenta" not in script.narration
    assert script.hook not in script.caption
    assert script.caption.endswith("#jiujitsu #bjj #kimono")


def test_plano_de_filmagem_acompanha_a_fala():
    script = build_script(title="Kimono Koral Trançado")
    assert len(script.shots) == 5 and script.shots[0].startswith("Abertura") and script.shots[-1].startswith("Final")


@pytest.mark.parametrize("claim", ["últimas unidades", "só hoje", "corra", "todo mundo", "melhor", "garantido", "imperdível", "acaba", "resistente", "durável", "qualidade"])
def test_roteiro_nao_usa_persuasao_falsa_nem_elogio_inventado(claim):
    """Escassez, urgência e elogio de qualidade ficam de fora: o que o banco não sabe, o texto não afirma."""
    for title in ("Kimono Koral Trançado", "Faixa Jiu-Jitsu Adulto", "Rashguard Manga Longa"):
        script = build_script(title=title)
        assert claim not in (script.narration + script.caption).lower()


def test_o_gancho_varia_entre_produtos_mas_e_estavel_para_o_mesmo():
    titles = [f"Kimono Modelo {n}" for n in range(30)]
    hooks = {build_script(title=t).hook.replace(short_title(t), "{name}") for t in titles}
    assert len(hooks) == 3  # os três ganchos aparecem
    assert build_script(title=titles[0]).hook == build_script(title=titles[0]).hook


def test_roteiro_poe_a_linha_de_publicidade_na_frente_da_legenda():
    script = build_script(title="Kimono", ad_label="📢 Publicidade")
    assert script.caption.startswith("📢 Publicidade\n\n🥋 Kimono")
    assert "Publicidade" not in script.narration  # a etiqueta não entra na fala


def test_url_da_loja_so_com_id_numerico():
    assert shop_url(123456) == "https://shopee.com.br/shop/123456"
    assert shop_url("abc") is None and shop_url(None) is None


# --- endpoint -------------------------------------------------------------


def add_shopee(db, external_id, title, changes, *, commission="0.10", rating="4.8", sales=100, shop_id=777, source="shopee"):
    product = Product(
        source=source,
        external_id=external_id,
        title=title,
        url=f"https://shopee.com.br/produto/{external_id}",
        image_url="https://img/x.jpg",
        shop_name="Loja BJJ",
        price=Decimal(changes[-1][1]),
        commission_rate=Decimal(commission) if commission is not None else None,
        rating=Decimal(rating) if rating is not None else None,
        sales=sales,
        raw={"shopId": shop_id},
        first_seen_at=NOW - timedelta(days=changes[0][0]),
        last_seen_at=NOW,
    )
    product.snapshots = [PriceSnapshot(price=Decimal(p), collected_at=NOW - timedelta(days=d)) for d, p in changes]
    db.add(product)
    db.commit()


DROP = [(20, "500"), (10, "500"), (0, "400")]  # 20% abaixo do normal e no menor preço: oferta
FLAT = [(20, "300"), (10, "300"), (0, "300")]  # sem queda: sem oferta


@pytest.fixture
def client(sessions):
    with TestClient(make_app(sessions)) as c:
        yield c


def test_exige_token(client):
    assert client.get("/api/video-picks").status_code == 401


def test_lista_so_shopee_e_so_oferta_por_padrao(client, db):
    add_shopee(db, "1.1", "Kimono Jiu Jitsu Koral Azul", DROP)
    add_shopee(db, "1.2", "Kimono Jiu Jitsu Atama Branco", FLAT)
    add_shopee(db, "ml:1", "Kimono Jiu Jitsu Vulkan Preto", DROP, source="mercadolivre")

    body = client.get("/api/video-picks", headers=AUTH).json()

    assert body["total"] == 1
    item = body["items"][0]
    assert item["title"] == "Kimono Jiu Jitsu Koral Azul"
    assert item["status"] == "offer" and item["real_discount_pct"] == 20
    assert item["commission_pct"] == 10.0 and item["commission_estimate"] == 40.0  # 10% de R$ 400
    assert item["rating"] == 4.8 and item["sales"] == 100
    assert item["shop_name"] == "Loja BJJ" and item["shop_url"] == "https://shopee.com.br/shop/777"
    assert "Kimono Jiu Jitsu Koral Azul" in item["script"]["hook"]
    assert "R$" not in item["script"]["narration"] and len(item["script"]["shots"]) == 5


def test_todas_inclui_o_que_nao_e_oferta_sem_frase_de_desconto(client, db):
    add_shopee(db, "1.1", "Kimono Jiu Jitsu Koral Azul", DROP)
    add_shopee(db, "1.2", "Kimono Jiu Jitsu Atama Branco", FLAT)

    body = client.get("/api/video-picks?include=all", headers=AUTH).json()

    assert body["total"] == 2
    flat = next(i for i in body["items"] if i["title"].endswith("Atama Branco"))
    assert flat["status"] == "no_offer" and flat["real_discount_pct"] is None
    assert "%" not in flat["script"]["narration"]


def test_ordena_por_ganho_esperado_e_depois_pelo_que_pedir(client, db):
    add_shopee(db, "1.1", "Kimono Jiu Jitsu Koral Azul", DROP, commission="0.05")  # R$ 20 por venda
    add_shopee(db, "1.2", "Kimono Jiu Jitsu Atama Branco", [(20, "300"), (10, "300"), (0, "240")], commission="0.15")  # R$ 36
    add_shopee(db, "1.3", "Kimono Jiu Jitsu Vulkan Preto", [(20, "1000"), (10, "1000"), (0, "800")], commission=None)  # sem taxa

    titles = [i["title"] for i in client.get("/api/video-picks", headers=AUTH).json()["items"]]
    assert titles == ["Kimono Jiu Jitsu Atama Branco", "Kimono Jiu Jitsu Koral Azul", "Kimono Jiu Jitsu Vulkan Preto"]  # sem taxa vai para o fim

    by_rate = [i["commission_pct"] for i in client.get("/api/video-picks?sort=comissao", headers=AUTH).json()["items"]]
    assert by_rate == [15.0, 5.0, None]


def test_filtros_de_nota_e_comissao(client, db):
    add_shopee(db, "1.1", "Kimono Jiu Jitsu Koral Azul", DROP, commission="0.05", rating="4.9")
    add_shopee(db, "1.2", "Kimono Jiu Jitsu Atama Branco", DROP, commission="0.20", rating="4.1")
    add_shopee(db, "1.3", "Kimono Jiu Jitsu Vulkan Preto", DROP, commission=None, rating=None)

    def titles(query):
        return {i["title"] for i in client.get(f"/api/video-picks?{query}", headers=AUTH).json()["items"]}

    assert titles("min_rating=4.5") == {"Kimono Jiu Jitsu Koral Azul"}  # sem nota não passa pelo filtro de nota
    assert titles("min_commission_pct=10") == {"Kimono Jiu Jitsu Atama Branco"}  # sem taxa também não passa
    assert len(titles("min_commission_pct=0")) == 3


def test_limite_corta_a_lista_mas_total_conta_tudo(client, db):
    for n in range(3):
        add_shopee(db, f"1.{n}", f"Kimono Jiu Jitsu Modelo{n} Azul", DROP)

    body = client.get("/api/video-picks?limit=2", headers=AUTH).json()

    assert body["total"] == 3 and len(body["items"]) == 2


def test_parametros_invalidos_dao_422(client):
    assert client.get("/api/video-picks?sort=outro", headers=AUTH).status_code == 422
    assert client.get("/api/video-picks?include=tudo", headers=AUTH).status_code == 422
