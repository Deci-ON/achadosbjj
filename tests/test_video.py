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


def test_roteiro_de_oferta_usa_o_desconto_medido():
    script = build_script(
        title="Kimono Koral Trançado",
        price=Decimal("399.90"),
        is_offer=True,
        reference_price=Decimal("520"),
        real_discount_pct=23,
        rating=Decimal("4.86"),
        sales=1234,
    )
    assert script.hook == "Kimono Koral Trançado por R$ 399,90? Está 23% abaixo do preço normal."
    assert "R$ 520,00" in script.points[0] and "30 dias" in script.points[0]
    assert "Nota 4.9 de 5" in " ".join(script.points)
    assert "Mais de 1.200 vendidos." in script.points
    assert script.narration.startswith(script.hook) and script.narration.endswith(script.closing)
    assert script.caption.endswith("#jiujitsu #bjj #kimono")


def test_roteiro_sem_oferta_nao_afirma_desconto():
    script = build_script(title="Kimono Koral", price=Decimal("399.90"), is_offer=False, reference_price=Decimal("520"), real_discount_pct=23)
    assert "abaixo" not in script.narration and "%" not in script.narration
    assert script.hook == "Kimono Koral por R$ 399,90."


def test_roteiro_poe_a_linha_de_publicidade_na_frente_da_legenda():
    script = build_script(title="Kimono", price=Decimal("100"), is_offer=False, ad_label="📢 Publicidade")
    assert script.caption.startswith("📢 Publicidade\n\n")
    assert "Publicidade" not in script.narration  # a voz não lê a etiqueta


def test_vendas_arredondam_para_baixo():
    low = build_script(title="X", price=Decimal("10"), is_offer=False, sales=87)
    assert "Mais de 80 vendidos." in low.points
    tiny = build_script(title="X", price=Decimal("10"), is_offer=False, sales=5)
    assert "Mais de 5 vendidos." in tiny.points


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
    assert item["script"]["hook"].startswith("Kimono Jiu Jitsu Koral Azul por R$ 400,00? Está 20% abaixo")


def test_todas_inclui_o_que_nao_e_oferta_sem_frase_de_desconto(client, db):
    add_shopee(db, "1.1", "Kimono Jiu Jitsu Koral Azul", DROP)
    add_shopee(db, "1.2", "Kimono Jiu Jitsu Atama Branco", FLAT)

    body = client.get("/api/video-picks?include=all", headers=AUTH).json()

    assert body["total"] == 2
    flat = next(i for i in body["items"] if i["title"].endswith("Atama Branco"))
    assert flat["status"] == "no_offer" and flat["real_discount_pct"] is None
    assert "abaixo" not in flat["script"]["narration"]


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
