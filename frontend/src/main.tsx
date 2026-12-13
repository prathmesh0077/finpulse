import {useEffect, useRef, useState, type ReactNode} from 'react';
import {createRoot} from 'react-dom/client';
import {BrowserRouter, Link, NavLink, Route, Routes, useNavigate, useParams, useSearchParams} from 'react-router-dom';
import {Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, Pie, PieChart, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis} from 'recharts';
import {api, useApi, write, type Article, type Company, type Dashboard, type Label, type Run} from './api';
import './style.css';

const labels: Label[] = ['positive', 'neutral', 'negative'];
const colors = {positive: '#047857', neutral: '#52637d', negative: '#b42336'};
const palette = ['#105dcb', '#047857', '#b42336', '#7845b9', '#9a4c04'];
const percent = (value: number) => new Intl.NumberFormat('en', {style: 'percent', maximumFractionDigits: 1}).format(value);
const fixed = (value: number | null) => value === null ? '—' : value.toFixed(2);
const shortDate = (value: string) => value.slice(5);
const number = (value: number) => value.toLocaleString();

function Panel({title, children}: {title: string; children: ReactNode}) {
  return <section className="panel"><h2>{title}</h2>{children}</section>;
}

function Status({error, children}: {error?: string; children?: ReactNode}) {
  return error ? <p className="notice error" role="alert">{error}</p> : <p className="notice" role="status">{children ?? 'Loading…'}</p>;
}

function Chart({label, children}: {label: string; children: React.ReactElement}) {
  return <div className="chart" role="group" aria-label={label}><ResponsiveContainer width="100%" height="100%">{children}</ResponsiveContainer></div>;
}

function Search() {
  const [term, setTerm] = useState('');
  const [query, setQuery] = useState('');
  const [active, setActive] = useState(false);
  const navigate = useNavigate();
  useEffect(() => {
    const timer = setTimeout(() => setQuery(term.trim()), 180);
    return () => clearTimeout(timer);
  }, [term]);
  const results = useApi<Company[]>(active ? '/companies/search?q=' + encodeURIComponent(query) : null);
  function pick(symbol: string) {
    setActive(false);
    setTerm('');
    navigate('/company/' + symbol);
  }
  return <form className="search" role="search" onSubmit={event => {event.preventDefault(); if (results.data?.[0]) pick(results.data[0].symbol);}}
    onBlur={event => {if (!event.currentTarget.contains(event.relatedTarget)) setActive(false);}}>
    <input aria-label="Find a company" placeholder="Company name or ticker" value={term} maxLength={80}
      onFocus={() => setActive(true)} onChange={event => {setActive(true); setTerm(event.target.value);}}
      onKeyDown={event => {if (event.key === 'Escape') setActive(false);}} />
    {active && <div className="search-results">{results.error ? <Status error={results.error}/> :
      results.data?.length ? results.data.slice(0, 7).map(item => <button type="button" key={item.symbol} onClick={() => pick(item.symbol)}>
        <strong>{item.symbol}</strong> {item.name}</button>) : <Status>{results.data ? 'No matching companies' : 'Searching…'}</Status>}</div>}
  </form>;
}

function DaysSelect({days, change}: {days: number; change: (value: number) => void}) {
  return <label>Period <select value={days} onChange={event => change(+event.target.value)}>
    <option value={7}>7 days</option><option value={30}>30 days</option><option value={90}>90 days</option>
  </select></label>;
}

function NewsTable({symbol, days, revision}: {symbol: string; days: number; revision: number}) {
  const [label, setLabel] = useState('');
  const [page, setPage] = useState(0);
  const {data, error, reload} = useApi<{total: number; items: Article[]}>(`/companies/${symbol}/news?days=${days}&offset=${page * 20}${label ? '&label=' + label : ''}`);
  useEffect(() => {reload();}, [revision]);
  return <Panel title="Headlines">
    <label>Sentiment <select value={label} onChange={event => {setLabel(event.target.value); setPage(0);}}>
      <option value="">All labels</option>{labels.map(item => <option key={item}>{item}</option>)}
    </select></label>
    {!data ? <Status error={error}/> : !data.items.length ? <Status>No scored headlines for these filters.</Status> :
      <><div className="table-wrap"><table><thead><tr><th>Headline</th><th>Published (ET)</th><th>Sentiment</th><th>Confidence</th></tr></thead>
        <tbody>{data.items.map(item => <tr key={item.id}><td>{item.url ?
          <a href={item.url} target="_blank" rel="noreferrer">{item.headline}</a> : item.headline}<small>{item.source}</small></td>
          <td>{new Date(item.published_at).toLocaleDateString('en-US', {timeZone: 'America/New_York'})}</td>
          <td><span className={'badge ' + item.label}>{item.label}</span></td><td>{percent(item.confidence)}</td></tr>)}</tbody></table></div>
        <div className="controls"><button disabled={!page} onClick={() => setPage(page - 1)}>Previous</button>
          <span>{page * 20 + 1}–{Math.min((page + 1) * 20, data.total)} of {data.total}</span>
          <button disabled={(page + 1) * 20 >= data.total} onClick={() => setPage(page + 1)}>Next</button></div></>}
  </Panel>;
}

function CompanyPicker({value, change}: {value: string; change: (symbol: string) => void}) {
  const {data, error} = useApi<Company[]>('/companies/search');
  return <>{error && <Status error={error}/>}<label>Company <select value={value} onChange={event => change(event.target.value)}>
    <option value="">Select a company</option>{data?.map(item => <option key={item.symbol} value={item.symbol}>{item.symbol} · {item.name}</option>)}
  </select></label></>;
}

function DashboardPage({newsOnly = false}: {newsOnly?: boolean}) {
  const {symbol: routeSymbol} = useParams();
  const [params, setParams] = useSearchParams();
  const catalog = useApi<Company[]>('/companies/search');
  const symbol = routeSymbol ?? params.get('symbol') ?? catalog.data?.[0]?.symbol;
  const [days, setDays] = useState(30);
  const [revision, setRevision] = useState(0);
  const [working, setWorking] = useState(false);
  const [message, setMessage] = useState('');
  const [refreshError, setRefreshError] = useState('');
  const refreshRequest = useRef(0);
  const {data, error, reload} = useApi<Dashboard>(symbol ? `/companies/${symbol}/dashboard?days=${days}` : null);
  useEffect(() => {
    setWorking(false); setMessage(''); setRefreshError('');
    return () => {refreshRequest.current++;};
  }, [symbol]);

  async function refresh() {
    const request = ++refreshRequest.current;
    setWorking(true); setMessage('Refreshing headlines…'); setRefreshError('');
    try {
      let run = await write<Run>(`/companies/${symbol}/news/refresh`);
      for (let attempt = 0; run.status === 'running' && attempt < 90; attempt++) {
        await new Promise(resolve => setTimeout(resolve, 1000));
        if (refreshRequest.current !== request) return;
        run = await api<Run>('/refresh-runs/' + run.id);
      }
      if (refreshRequest.current !== request) return;
      if (run.status === 'failed') throw new Error(run.error ?? 'Refresh failed');
      setMessage(run.status === 'completed' ? 'Headlines are up to date.' : 'Refresh is still running. Check again shortly.');
      reload(); setRevision(value => value + 1);
    } catch (err) {
      if (refreshRequest.current === request) {setMessage(''); setRefreshError((err as Error).message);}
    } finally {if (refreshRequest.current === request) setWorking(false);}
  }

  return <>
    <header className="page-heading">
      <div><p className="eyebrow">{newsOnly ? 'News explorer' : 'Sentiment overview'}</p>
        <h1>{data?.company.name ?? (newsOnly ? 'Financial headlines' : 'Company dashboard')}</h1>
        {data && <p className="muted">{data.company.symbol} · {data.company.exchange} · {data.source === 'synthetic' ? 'Fictional data' : 'Finnhub · Private'}</p>}</div>
      <div className="controls">{newsOnly && <CompanyPicker value={symbol ?? ''} change={value => setParams(value ? {symbol: value} : {})}/>}
        <DaysSelect days={days} change={setDays}/><button className="primary" disabled={!symbol || working} onClick={refresh}>{working ? 'Refreshing…' : 'Refresh news'}</button></div>
    </header>
    {refreshError && <Status error={refreshError}/>}
    {message && <Status>{message}</Status>}
    {!data && <Status error={error ?? catalog.error}/>}
    {data && <>
      <p className="freshness">{data.warning ? data.warning + ' · ' : ''}{data.last_refresh ? `Last refresh ${new Date(data.last_refresh).toLocaleString()}${data.stale ? ' · Stale' : ''}` : 'No refresh recorded yet'}</p>
      {!newsOnly && <>
        <div className="metrics"><Panel title="Sentiment score"><strong>{fixed(data.score)}</strong></Panel>
          <Panel title="Scored headlines"><strong>{number(data.total)}</strong></Panel>
          <Panel title="Positive"><strong className="positive">{data.total ? percent(data.distribution.positive / data.total) : '—'}</strong></Panel>
          <Panel title="Negative"><strong className="negative">{data.total ? percent(data.distribution.negative / data.total) : '—'}</strong></Panel></div>
        <div className="charts-grid"><Panel title="Sentiment trend"><Chart label="Daily mean sentiment and seven-day average">
          <LineChart data={data.trends}><CartesianGrid stroke="#e9edf3" vertical={false}/><XAxis dataKey="date" tickFormatter={shortDate}/><YAxis domain={[-1, 1]}/><Tooltip/><Legend/>
            <Line isAnimationActive={false} dataKey="score" name="Daily score" stroke={palette[0]} strokeWidth={2} dot={{r: 2}}/><Line isAnimationActive={false} dataKey="moving_average" name="7-day average" stroke={palette[3]} dot={false}/></LineChart>
        </Chart></Panel><Panel title="Label distribution">
          {data.total > 0 ? <><Chart label="Sentiment class distribution"><PieChart><Tooltip/><Pie isAnimationActive={false} nameKey="label" dataKey="count" innerRadius="52%" outerRadius="72%"
            data={labels.map(label => ({label, count: data.distribution[label]}))}>
            {labels.map(label => <Cell key={label} fill={colors[label]}/>)}</Pie></PieChart></Chart>
            <ul className="distribution">{labels.map(label => <li key={label}><span className={label}>{label}</span><strong>{data.distribution[label]}</strong></li>)}</ul></>
            : <Status>Refresh to load headlines.</Status>}
        </Panel></div>
        <Panel title="News volume"><Chart label="Scored headline count by day"><BarChart data={data.trends}><CartesianGrid stroke="#e9edf3" vertical={false}/>
          <XAxis dataKey="date" tickFormatter={shortDate}/><YAxis allowDecimals={false}/><Tooltip/><Bar isAnimationActive={false} dataKey="count" fill={palette[0]} radius={[3, 3, 0, 0]}/></BarChart></Chart></Panel>
      </>}
      {symbol && <NewsTable key={symbol + days} symbol={symbol} days={days} revision={revision}/>}
    </>}
  </>;
}

function Comparison() {
  const companies = useApi<Company[]>('/companies/search');
  const [selected, setSelected] = useState<string[]>([]);
  const [days, setDays] = useState(30);
  const query = selected.map(symbol => 'symbols=' + encodeURIComponent(symbol)).join('&');
  const {data, error} = useApi<Dashboard[]>(selected.length > 1 ? `/analytics/compare?${query}&days=${days}` : null);
  const rows = data?.[0].trends.map((entry, index) => ({date: entry.date, ...Object.fromEntries(
    data.map(series => [series.company.symbol, series.trends[index]?.score ?? null]))}));
  return <><header className="page-heading"><div><p className="eyebrow">Sentiment research</p><h1>Compare companies</h1></div><DaysSelect days={days} change={setDays}/></header>
    <Panel title="Select two to five companies"><div className="choices">{companies.data?.map(item => <label key={item.symbol}>
      <input type="checkbox" checked={selected.includes(item.symbol)} disabled={selected.length === 5 && !selected.includes(item.symbol)}
        onChange={event => setSelected(event.target.checked ? [...selected, item.symbol] : selected.filter(value => value !== item.symbol))}/> {item.symbol}</label>)}</div>
      {companies.error && <Status error={companies.error}/>}</Panel>
    {selected.length < 2 ? <Status>Select at least two companies to compare.</Status> : !data ? <Status error={error}/> : <>
      <Panel title="Daily sentiment"><Chart label="Daily sentiment by company"><LineChart data={rows}><CartesianGrid stroke="#e9edf3"/>
        <XAxis dataKey="date" tickFormatter={shortDate}/><YAxis domain={[-1, 1]}/><Tooltip/><Legend/>
        {data.map((item, index) => <Line isAnimationActive={false} key={item.company.symbol} dataKey={item.company.symbol} stroke={palette[index]} dot={{r: 2}}/>)}</LineChart></Chart></Panel>
      <Panel title="Coverage"><div className="table-wrap"><table><thead><tr><th>Company</th><th>News</th><th>Mean score</th><th>Positive</th><th>Negative</th></tr></thead><tbody>
        {data.map(item => <tr key={item.company.symbol}><td><Link to={'/company/' + item.company.symbol}>{item.company.symbol}</Link></td><td>{item.total}</td><td>{fixed(item.score)}</td>
          <td>{item.total ? percent(item.distribution.positive / item.total) : '—'}</td><td>{item.total ? percent(item.distribution.negative / item.total) : '—'}</td></tr>)}</tbody></table></div></Panel></>}
  </>;
}

type Pair = {date: string; sentiment: number; return: number};
type Relationship = {n: number; pearson: number | null; spearman: number | null; reason: string | null; pairs: Pair[]; rolling: {date: string; pearson: number}[]};
type CorrelationData = {same_session: Relationship; next_session: Relationship; price_source: string | null; news_source: string};

function Correlation() {
  const [symbol, setSymbol] = useState('');
  const [days, setDays] = useState(90);
  const [lag, setLag] = useState<'same_session' | 'next_session'>('next_session');
  const [status, setStatus] = useState('');
  const [importError, setImportError] = useState('');
  const {data, error, reload} = useApi<CorrelationData>(symbol ? `/companies/${symbol}/correlation?days=${days}` : null);
  const relation = data?.[lag];
  return <><header className="page-heading"><div><p className="eyebrow">Market research</p><h1>Sentiment and returns</h1></div>
    <div className="controls"><CompanyPicker value={symbol} change={value => {setSymbol(value); setStatus(''); setImportError('');}}/><DaysSelect days={days} change={setDays}/></div></header>
    <p className="muted">News is grouped by US market close. Correlations describe historical associations and are exploratory.</p>
    {!symbol ? <Status>Select a company to see the analysis.</Status> : !data ? <Status error={error}/> : <>
      <div className="controls"><label>Return window <select value={lag} onChange={event => setLag(event.target.value as typeof lag)}>
        <option value="next_session">Next session</option><option value="same_session">Same session</option></select></label>
        <span className="muted">Prices · {data.price_source ?? 'Unavailable'}</span></div>
      {relation && <><div className="metrics three"><Panel title="Pearson"><strong>{fixed(relation.pearson)}</strong></Panel>
        <Panel title="Spearman"><strong>{fixed(relation.spearman)}</strong></Panel><Panel title="Paired sessions"><strong>{relation.n}</strong></Panel></div>
        {relation.reason && <Status>{relation.reason}</Status>}
        {relation.pairs.length > 0 && <><Panel title="Sentiment versus adjusted-close return"><Chart label="Scatter plot of sentiment and percentage return">
          <ScatterChart><CartesianGrid stroke="#e9edf3"/><XAxis type="number" dataKey="sentiment" name="Sentiment" domain={[-1, 1]}/>
            <YAxis type="number" dataKey="return" name="Return" tickFormatter={percent}/><Tooltip formatter={(value, name) => name === 'Return' ? percent(Number(value)) : fixed(Number(value))}/>
            <Scatter isAnimationActive={false} data={relation.pairs} fill={palette[0]}/></ScatterChart></Chart></Panel>
          <Panel title="Rolling 30-session Pearson correlation">{relation.rolling.length ?
            <Chart label="Rolling Pearson correlation by session"><LineChart data={relation.rolling}><CartesianGrid stroke="#e9edf3"/><XAxis dataKey="date" tickFormatter={shortDate}/>
              <YAxis domain={[-1, 1]}/><Tooltip/><Line isAnimationActive={false} dataKey="pearson" stroke={palette[0]} dot={false}/></LineChart></Chart>
            : <Status>At least 20 paired observations are needed within a rolling window.</Status>}</Panel></>}
      </>}
      {data.news_source === 'finnhub' && <Panel title="Import permitted adjusted closes"><form className="controls" onSubmit={async event => {
        event.preventDefault(); setStatus('Importing…'); setImportError('');
        const form = new FormData(event.currentTarget);
        try {
          const file = form.get('csv');
          if (!(file instanceof File) || file.size > 500_000) throw new Error('Select a CSV under 500 KB.');
          const result = await write<{imported: number}>(`/companies/${symbol}/prices/import`, {provenance: form.get('provenance'), csv_text: await file.text()});
          setStatus(`${result.imported} rows imported.`); reload();
        } catch (err) {setStatus(''); setImportError((err as Error).message);}
      }}><label>CSV <input name="csv" type="file" accept=".csv,text/csv" required/></label>
        <label>Price source <input name="provenance" maxLength={200} required/></label><button className="primary">Import prices</button></form>
        {status && <Status>{status}</Status>}{importError && <Status error={importError}/>}</Panel>}
    </>}
  </>;
}

type ModelMetrics = {id: string; accuracy: number; macro_f1: number; weighted_f1: number; log_loss: number; warm_ms_per_headline: number; cold_ms: number; peak_rss_mib: number; artifact_mib: number; confusion: number[][]; per_class: Record<Label, {precision: number; recall: number; 'f1-score': number}>};
function Models() {
  const results = useApi<{models: ModelMetrics[]; message?: string; dataset?: string}>('/evaluation/models');
  const config = useApi<{finbert_cached: boolean}>('/models');
  const [output, setOutput] = useState<{label: Label; confidence: number; score: number}>();
  const [error, setError] = useState('');
  const [working, setWorking] = useState(false);
  return <><header className="page-heading"><div><p className="eyebrow">Local inference</p><h1>Model evaluation</h1></div></header>
    <Panel title="FinBERT compared with TF-IDF and Logistic Regression">
      {results.error ? <Status error={results.error}/> : !results.data?.models.length ? <Status>{results.data?.message}</Status> : <>
        <p className="muted">{results.data.dataset}</p><div className="table-wrap"><table><thead><tr><th>Model</th><th>Accuracy</th><th>Macro F1</th><th>Weighted F1</th><th>Log loss</th><th>Cold start ms</th><th>Warm ms/headline</th><th>Peak RSS MiB</th><th>Artifact MiB</th></tr></thead>
          <tbody>{results.data.models.map(item => <tr key={item.id}><th>{item.id}</th><td>{fixed(item.accuracy)}</td><td>{fixed(item.macro_f1)}</td><td>{fixed(item.weighted_f1)}</td><td>{fixed(item.log_loss)}</td><td>{fixed(item.cold_ms)}</td><td>{fixed(item.warm_ms_per_headline)}</td><td>{fixed(item.peak_rss_mib)}</td><td>{fixed(item.artifact_mib)}</td></tr>)}</tbody></table></div>
        <div className="charts-grid">{results.data.models.map(item => <div key={item.id} className="matrix">
          <h3>{item.id} confusion matrix</h3><table><thead><tr><th>Actual ↓ / predicted →</th>{labels.map(label => <th key={label}>{label}</th>)}</tr></thead>
            <tbody>{item.confusion.map((row, index) => <tr key={labels[index]}><th>{labels[index]}</th>{row.map((value, col) => <td key={labels[col]}>{value}</td>)}</tr>)}</tbody></table>
          <table><thead><tr><th>Label</th><th>Precision</th><th>Recall</th><th>F1</th></tr></thead><tbody>{labels.map(label =>
            <tr key={label}><th>{label}</th><td>{fixed(item.per_class[label].precision)}</td><td>{fixed(item.per_class[label].recall)}</td><td>{fixed(item.per_class[label]['f1-score'])}</td></tr>)}</tbody></table>
        </div>)}</div>
      </>}
    </Panel>
    <Panel title="Try a headline"><form onSubmit={async event => {
      event.preventDefault(); setError(''); setOutput(undefined); setWorking(true);
      const headline = new FormData(event.currentTarget).get('headline');
      try {setOutput(await write('/sentiment/analyze', {headline}));}
      catch (err) {setError((err as Error).message);} finally {setWorking(false);}
    }}><label className="block">Financial headline<textarea name="headline" rows={3} maxLength={1200} required/></label>
      <button className="primary" disabled={working || !config.data?.finbert_cached}>{working ? 'Analyzing…' : 'Analyze with FinBERT'}</button></form>
      {config.data && !config.data.finbert_cached && <Status>Download FinBERT in the local environment to enable analysis.</Status>}
      {error && <Status error={error}/>}
      {output && <p role="status"><span className={'badge ' + output.label}>{output.label}</span> {percent(output.confidence)} confidence · Score {fixed(output.score)}</p>}</Panel>
  </>;
}

function Methodology() {
  return <><header className="page-heading"><div><p className="eyebrow">FinPulse</p><h1>Methodology</h1></div></header>
    <Panel title="Headline sentiment"><p>FinBERT classifies English financial headlines. The score subtracts negative probability from positive probability. Confidence is the largest class probability. A headline shared across companies gets the same score, which may miss company-specific implications.</p></Panel>
    <Panel title="Data and timing"><p>The synthetic workspace uses fictional companies, headlines, scores and prices. Live mode uses private Finnhub news and permitted price data. The dashboard groups headlines by Eastern calendar day. The correlation view assigns news to exchange sessions using US market closes and shows gaps when data is missing.</p></Panel>
    <Panel title="Model comparison"><p>The baseline uses TF-IDF and Logistic Regression. The comparison uses the same independently authored test headlines for both models. Results reflect the categories and writing style of that benchmark.</p></Panel>
    <Panel title="API"><p><a href="/api/docs">Explore the FastAPI documentation</a>.</p></Panel>
  </>;
}

function App() {
  const {data} = useApi<{source: string}>('/ready');
  return <div className="shell"><aside className="sidebar">
    <Link to="/" className="brand"><span className="brand-mark" aria-hidden="true">↗</span> FinPulse</Link>
    <nav aria-label="Main navigation">
      <NavLink to="/" end>Overview</NavLink><NavLink to="/news">News explorer</NavLink><NavLink to="/compare">Compare</NavLink>
      <NavLink to="/correlation">Sentiment &amp; returns</NavLink><NavLink to="/models">Model evaluation</NavLink><NavLink to="/about">Methodology</NavLink>
    </nav>
    <span className="workspace">{data?.source === 'synthetic' ? 'Synthetic workspace' : 'Local workspace'}</span>
  </aside><div className="content"><div className="top"><Search/></div><main>
    <Routes><Route index element={<DashboardPage/>}/><Route path="/company/:symbol" element={<DashboardPage/>}/>
      <Route path="/news" element={<DashboardPage newsOnly/>}/><Route path="/compare" element={<Comparison/>}/>
      <Route path="/correlation" element={<Correlation/>}/><Route path="/models" element={<Models/>}/>
      <Route path="/about" element={<Methodology/>}/><Route path="*" element={<Status>Page not found. <Link to="/">Open dashboard</Link>.</Status>}/></Routes>
  </main></div></div>;
}

createRoot(document.getElementById('root')!).render(<BrowserRouter><App/></BrowserRouter>);
