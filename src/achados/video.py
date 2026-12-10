"""Aba "Vídeo": escolher produtos da Shopee para um vídeo (Shopee Vídeo, Reels, TikTok) e deixar o texto pronto.

Tudo aqui é puro (sem banco nem rede). O vídeo é do dono da conta (ele filma o produto), então a fala e a legenda
não falam de preço nem de avaliação nem levam número nenhum: o vídeo vale em qualquer dia e vende pelo desejo, não
pela vitrine. Preço, desconto real, comissão, nota e vendas ficam só no card, para ESCOLHER o produto.

Persuasão sem mentira: gancho de identificação (quem treina) -> visualização do produto no treino -> chamada clara
para tocar no produto marcado. Fica de fora tudo o que seria falso ou o banco não sabe: "últimas unidades", "só hoje",
"todo mundo está comprando", elogio de qualidade (material, caimento, durabilidade) e qualquer número.

A comissão é ESTIMADA: taxa que a API de afiliados da Shopee informa (`commissionRate`, fração: 0.0825 = 8,25%)
vezes o preço de tabela (`priceMin`). Pix, cupom e a divisão entre a parte da loja e a da Shopee não entram.
"""

import re
import zlib
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from achados.messages import clean_title

HOOK_TITLE_LIMIT = 60  # o título da Shopee é longo; no gancho falado cabe o começo
BASE_HASHTAGS = ("#jiujitsu", "#bjj")

# Palavra do título -> hashtag. Só o que o título já diz.
_TITLE_HASHTAGS = (
    ("kimono", "#kimono"),
    ("rash", "#rashguard"),
    ("faixa", "#faixabjj"),
    ("bermuda", "#bermudajiujitsu"),
    ("shorts", "#shortsjiujitsu"),
    ("luva", "#mma"),
    ("protetor bucal", "#protetorbucal"),
    ("no gi", "#nogi"),
)


def commission_pct(rate: Decimal | float | None) -> float | None:
    """0.0825 -> 8.25 (a API manda fração)."""
    if rate is None:
        return None
    return float((Decimal(str(rate)) * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def estimated_commission(price: Decimal | float, rate: Decimal | float | None) -> float | None:
    """Comissão estimada por unidade vendida, em reais (preço de tabela x taxa)."""
    if rate is None:
        return None
    value = Decimal(str(price)) * Decimal(str(rate))
    return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def short_title(title: str, limit: int = HOOK_TITLE_LIMIT) -> str:
    """O começo do título, cortado numa palavra inteira."""
    name = clean_title(title)
    if len(name) <= limit:
        return name
    cut = name[:limit].rsplit(" ", 1)[0].rstrip(" ,.-–—|/")
    return cut or name[:limit]


def hashtags(title: str) -> list[str]:
    lowered = title.lower()
    found = [tag for word, tag in _TITLE_HASHTAGS if word in lowered]
    return list(dict.fromkeys([*BASE_HASHTAGS, *found]))


@dataclass(frozen=True)
class VideoScript:
    hook: str  # a primeira frase (3 s)
    points: list[str]  # o meio
    closing: str  # a chamada final
    narration: str  # hook + points + closing, para ler em voz alta ou virar legenda na tela
    caption: str  # legenda do post: nome, ação, pergunta e hashtags
    hashtags: list[str]
    shots: list[str]  # o que filmar, na ordem da fala


# Três ganchos (a mesma abertura em vídeos seguidos cansa): identificação, curiosidade e "treino sério". Um por produto,
# sempre o mesmo para o mesmo título, para o texto não mudar entre duas aberturas da aba.
_HOOKS = (
    "Se você treina jiu-jitsu, vai querer esse: {name}.",
    "Vou te mostrar um item pro seu treino: {name}.",
    "Treino sério pede equipamento à altura: {name}.",
)
_POINTS = ("Olha ele de perto.", "Já imagina ele na sua mochila no próximo treino.")
_CTA = "Toque no produto marcado aqui no vídeo e garanta o seu."
# A legenda é texto de post, não a fala escrita de novo: nome, o que fazer, uma pergunta que puxa comentário.
_CAPTION_ACTION = "Toque no produto marcado no vídeo e garanta o seu."
_CAPTION_ASK = "Qual item de jiu-jitsu você quer ver por aqui? Comenta 👇"
# Um plano de filmagem que serve a qualquer produto, uma cena por trecho da fala.
_SHOTS = (
    "Abertura (gancho): o produto inteiro na mão, de frente para a câmera.",
    "Close nos detalhes: etiqueta, costura, acabamento, o que mostrar de perto.",
    "Você pegando, vestindo ou usando o produto.",
    "Cena de treino ou o produto indo na mochila.",
    "Final (chamada): produto de novo em foco e o dedo apontando para baixo, onde está o produto marcado.",
)


def _pick_hook(name: str) -> str:
    return _HOOKS[zlib.crc32(name.casefold().encode()) % len(_HOOKS)].format(name=name)


def build_script(*, title: str, ad_label: str = "") -> VideoScript:
    name = short_title(title)
    hook = _pick_hook(name)
    points = list(_POINTS)
    narration = " ".join([hook, *points, _CTA])

    tags = hashtags(title)
    caption = "\n\n".join(part for part in (ad_label.strip(), f"🥋 {name}", _CAPTION_ACTION, _CAPTION_ASK, " ".join(tags)) if part)
    return VideoScript(hook=hook, points=points, closing=_CTA, narration=narration, caption=caption, hashtags=tags, shots=list(_SHOTS))


_SHOP_ID = re.compile(r"^\d+$")


def shop_url(shop_id) -> str | None:
    """Página da loja na Shopee, para pedir autorização ao vendedor. None se o id não for numérico."""
    text = str(shop_id or "").strip()
    return f"https://shopee.com.br/shop/{text}" if _SHOP_ID.match(text) else None


SORTS = ("ganho", "comissao", "desconto", "nota", "vendas")


def sort_key(sort: str):
    """Chave de ordenação (maior primeiro) de um item já montado; o que não tem o dado vai para o fim."""

    def value(item) -> float:
        match sort:
            case "comissao":
                v = item.commission_pct
            case "desconto":
                v = item.real_discount_pct
            case "nota":
                v = item.rating
            case "vendas":
                v = item.sales
            case _:
                v = item.commission_estimate
        return float(v) if v is not None else -1.0

    return lambda item: (value(item), item.score)
