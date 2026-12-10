import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { api, type VideoPick, type VideoPicksResponse, type VideoSort } from "../api";
import { CopyButton, ErrorBox, ScoreBadge, Spinner, StatusBadge } from "../components";
import { STATUS_LABEL, money, relative } from "../format";

const SORTS: { value: VideoSort; label: string; hint: string }[] = [
  { value: "ganho", label: "Ganho por venda", hint: "Comissão estimada em R$ (preço x taxa da Shopee)" },
  { value: "comissao", label: "Taxa de comissão", hint: "Maior percentual de comissão" },
  { value: "desconto", label: "Desconto real", hint: "Maior queda sobre o preço normal medido" },
  { value: "nota", label: "Nota", hint: "Melhor avaliação dos compradores" },
  { value: "vendas", label: "Vendas", hint: "Mais vendidos" },
];

const isSort = (value: string | null): value is VideoSort => SORTS.some((s) => s.value === value);

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div title={hint} className="rounded-md bg-slate-50 px-2.5 py-1.5 ring-1 ring-slate-200">
      <p className="text-[11px] uppercase tracking-wide text-slate-500">{label}</p>
      <p className="text-sm font-semibold">{value}</p>
    </div>
  );
}

function ScriptBlock({ pick }: { pick: VideoPick }) {
  const { script } = pick;
  return (
    <details className="mt-3 rounded-md bg-slate-50 p-3 ring-1 ring-slate-200">
      <summary className="cursor-pointer text-sm font-medium text-slate-700">Roteiro e legenda</summary>
      <div className="mt-2 space-y-2 text-sm">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Narração (sem preço: o vídeo pode ser reaproveitado)</p>
          <p className="mt-0.5 whitespace-pre-wrap">{script.narration}</p>
        </div>
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Legenda do post</p>
          <p className="mt-0.5 whitespace-pre-wrap">{script.caption}</p>
        </div>
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-amber-700">Só para o post de hoje (muda com o preço, não pôr no vídeo)</p>
          <p className="mt-0.5 whitespace-pre-wrap">{script.today}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <CopyButton text={script.narration} label="Copiar narração" />
          <CopyButton text={script.caption} label="Copiar legenda" />
          <CopyButton text={script.today} label="Copiar preço de hoje" />
        </div>
      </div>
    </details>
  );
}

function PickCard({ pick }: { pick: VideoPick }) {
  const isOffer = pick.status === "offer";
  return (
    <li className="rounded-lg border-l-4 border-l-orange-500 bg-white p-3 shadow-sm ring-1 ring-slate-200">
      <div className="flex gap-3">
        {pick.image_url ? (
          <img src={pick.image_url} alt="" loading="lazy" className="size-24 shrink-0 rounded-md object-contain" />
        ) : (
          <div className="size-24 shrink-0 rounded-md bg-slate-100" />
        )}
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={pick.status} label={STATUS_LABEL[pick.status]} />
            <ScoreBadge score={pick.score} />
            {pick.shop_name && <span className="truncate text-xs text-slate-500">{pick.shop_name}</span>}
          </div>
          <Link to={`/produto/${pick.id}`} className="mt-1 block truncate font-medium hover:underline" title={pick.title}>
            {pick.title}
          </Link>
          <p className="mt-0.5 text-sm">
            <span className="text-lg font-semibold">{money(pick.price)}</span>
            {isOffer && pick.reference_price != null && pick.real_discount_pct != null && (
              <span className="ml-2 text-slate-600">
                <b className="text-emerald-700">−{pick.real_discount_pct}%</b> sobre {money(pick.reference_price)} (preço normal)
              </span>
            )}
          </p>
          <p className="text-xs text-slate-500">
            {pick.observed_days} dias de histórico · visto {relative(pick.last_seen_at)}
          </p>
        </div>
      </div>

      <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
        <Stat
          label="Comissão"
          value={pick.commission_pct != null ? `${pick.commission_pct.toLocaleString("pt-BR")}%` : "—"}
          hint="Taxa informada pela API de afiliados da Shopee"
        />
        <Stat
          label="Ganho por venda"
          value={pick.commission_estimate != null ? `≈ ${money(pick.commission_estimate)}` : "—"}
          hint="Estimativa: preço de tabela x taxa. Pix, cupom e a divisão loja/Shopee não entram."
        />
        <Stat label="Nota" value={pick.rating != null ? `${pick.rating.toLocaleString("pt-BR")} ★` : "—"} />
        <Stat label="Vendas" value={pick.sales != null ? pick.sales.toLocaleString("pt-BR") : "—"} />
      </div>

      <ScriptBlock pick={pick} />

      <div className="mt-3 flex flex-wrap items-center gap-2">
        {pick.image_url && (
          <a
            href={pick.image_url}
            target="_blank"
            rel="noreferrer"
            className="rounded-md px-3 py-1.5 text-sm font-medium text-slate-700 ring-1 ring-slate-300 hover:bg-slate-50"
          >
            Abrir imagem
          </a>
        )}
        <a
          href={pick.affiliate_url ?? pick.url}
          target="_blank"
          rel="noreferrer"
          className="rounded-md px-3 py-1.5 text-sm font-medium text-slate-700 ring-1 ring-slate-300 hover:bg-slate-50"
        >
          Abrir na Shopee
        </a>
        {pick.shop_url && (
          <a
            href={pick.shop_url}
            target="_blank"
            rel="noreferrer"
            title="Para pedir autorização ao vendedor antes de usar a imagem dele"
            className="rounded-md px-3 py-1.5 text-sm font-medium text-slate-700 ring-1 ring-slate-300 hover:bg-slate-50"
          >
            Página da loja
          </a>
        )}
      </div>
    </li>
  );
}

export function Video() {
  const [params, setParams] = useSearchParams();
  const sort: VideoSort = isSort(params.get("sort")) ? (params.get("sort") as VideoSort) : "ganho";
  const include = params.get("include") === "all" ? "all" : "offers";
  const minRating = Number(params.get("nota") ?? 0) || 0;
  const minCommission = Number(params.get("comissao") ?? 0) || 0;

  const [data, setData] = useState<VideoPicksResponse | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  function update(next: Record<string, string>) {
    const merged = new URLSearchParams(params);
    for (const [key, value] of Object.entries(next)) {
      if (value) merged.set(key, value);
      else merged.delete(key);
    }
    setParams(merged, { replace: true });
  }

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    api
      .videoPicks({ include, sort, minRating, minCommission })
      .then((body) => !cancelled && (setData(body), setError("")))
      .catch((exc: Error) => !cancelled && setError(exc.message))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [include, sort, minRating, minCommission]);

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-lg font-semibold">Produtos para vídeo</h1>
        <p className="text-sm text-slate-600">
          Só Shopee (é a loja cuja API informa a comissão). O desconto é o medido no nosso histórico, não o que o vendedor declara. A comissão é uma
          estimativa sobre o preço de tabela. Antes de usar a imagem do vendedor, peça autorização a ele.
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <div className="flex gap-2" role="tablist" aria-label="Quais produtos">
          {(
            [
              ["offers", "Só ofertas de verdade"],
              ["all", "Também sem oferta"],
            ] as const
          ).map(([value, label]) => (
            <button
              key={value}
              role="tab"
              aria-selected={include === value}
              title={value === "all" ? "Inclui produtos em aprendizado e sem queda real; o roteiro deles não fala em desconto" : undefined}
              onClick={() => update({ include: value === "offers" ? "" : value })}
              className={`rounded-full px-3 py-1 text-sm font-medium ring-1 ring-inset ${
                include === value ? "bg-slate-900 text-white ring-slate-900" : "bg-white text-slate-700 ring-slate-300 hover:bg-slate-50"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
        <label className="flex items-center gap-2 text-sm text-slate-600">
          Ordenar por
          <select
            value={sort}
            onChange={(e) => update({ sort: e.target.value === "ganho" ? "" : e.target.value })}
            title={SORTS.find((s) => s.value === sort)?.hint}
            className="rounded-md border border-slate-300 bg-white px-2 py-1"
          >
            {SORTS.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-2 text-sm text-slate-600">
          Nota mínima
          <select
            value={minRating}
            onChange={(e) => update({ nota: e.target.value === "0" ? "" : e.target.value })}
            className="rounded-md border border-slate-300 bg-white px-2 py-1"
          >
            {[0, 4, 4.5, 4.8].map((n) => (
              <option key={n} value={n}>
                {n === 0 ? "qualquer" : `${n}+`}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-2 text-sm text-slate-600">
          Comissão mínima
          <select
            value={minCommission}
            onChange={(e) => update({ comissao: e.target.value === "0" ? "" : e.target.value })}
            className="rounded-md border border-slate-300 bg-white px-2 py-1"
          >
            {[0, 5, 8, 10, 15].map((n) => (
              <option key={n} value={n}>
                {n === 0 ? "qualquer" : `${n}%+`}
              </option>
            ))}
          </select>
        </label>
      </div>

      {error && <ErrorBox message={error} />}
      {loading && !data ? (
        <Spinner />
      ) : data && data.items.length === 0 ? (
        <p className="rounded-md bg-white p-6 text-center text-sm text-slate-600 ring-1 ring-slate-200">
          {include === "offers"
            ? 'Nenhuma oferta de verdade da Shopee com esses filtros. Tente "Também sem oferta" ou afrouxe a nota e a comissão.'
            : "Nada por aqui com esses filtros."}
        </p>
      ) : (
        <>
          {data && (
            <p className="text-xs text-slate-500">
              {data.total} produto(s){data.total > data.items.length ? `, mostrando os ${data.items.length} primeiros` : ""}
            </p>
          )}
          <ul className={`space-y-3 ${loading ? "opacity-60" : ""}`}>{data?.items.map((pick) => <PickCard key={pick.id} pick={pick} />)}</ul>
        </>
      )}
    </div>
  );
}
