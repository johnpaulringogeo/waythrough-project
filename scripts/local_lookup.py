"""Fill the city lookups on three guides (EN + ES) from data/authorities/*.json and
data/income-limits-2026.json. Rerun after any housing authority data change.
Usage: python scripts/local_lookup.py [--check]     (--check: exit 1 if a page is out of date)
Each page holds <!-- lookup:KIND:start --> ... <!-- lookup:KIND:end --> markers; only that part is written."""
import glob, html, json, re, sys

LIMITS = json.load(open('data/income-limits-2026.json', encoding='utf-8'))['areas']
PAGES = [  # path, kind, lang, prefix to the housing authority pages
    ('resources/guides/how-long-does-section-8-take.html', 'wait', 'en', '../housing-authorities/'),
    ('es/recursos/guias/cuanto-tarda-seccion-8.html', 'wait', 'es', '../autoridades-de-vivienda/'),
    ('resources/guides/section-8-income-limits.html', 'income', 'en', '../housing-authorities/'),
    ('resources/guides/section-8-income-limits.html', 'income-table', 'en', '../housing-authorities/'),
    ('es/recursos/guias/limites-ingreso-seccion-8.html', 'income', 'es', '../autoridades-de-vivienda/'),
    ('es/recursos/guias/limites-ingreso-seccion-8.html', 'income-table', 'es', '../autoridades-de-vivienda/'),
    ('blog/posts/moving-with-section-8-voucher.html', 'move', 'en', '../../resources/housing-authorities/'),
    ('es/blog/posts/mudarse-con-voucher-section-8.html', 'move', 'es', '../../recursos/autoridades-de-vivienda/'),
]
T = {
 'en': dict(
  pick='Choose a city', city='City', wait_h='Is the Section 8 list open where you live?',
  wait_p='Pick your city to see its Section 8 list, the phone number, and the date we last checked.',
  move_h='Who handles vouchers where you want to go?',
  move_p='Pick the city you are moving to. Their waiting list does not apply to you when you transfer a voucher you already use.',
  inc_h='Check the 2026 limit for your city', inc_p='These are HUD\'s limits, in effect since May 1, 2026.',
  size='People in your household', inc='Yearly income before taxes, for everyone (optional)',
  priv='Your income stays on your device. We don\'t see it or save it.',
  list='Section 8 list', checked='Last checked', call='Call', more='Full details and how to apply', more_m='About this housing authority',
  missing='Your city isn\'t here?', pha='Find your housing authority in HUD\'s directory', hud='Look up any county on HUD\'s site',
  eli='Lowest-income limit (at least 75% of new vouchers go to this group)', vli='Usual Section 8 limit', li='Higher limit (only some families)',
  r1='You are under the lowest-income limit. Most new vouchers go to people in this group.',
  r2='You are under the usual Section 8 limit, so your income fits.',
  r3='You are over the usual limit but under the higher one. Most new applicants at this income don\'t qualify, but some do, such as families already in federal housing.',
  r4='You are over the Section 8 limits for this area. Other housing programs allow higher incomes.',
  area='HUD area', tsum='See the usual limit for all 66 cities', tcap='Usual Section 8 income limit (50% of area median), 2026, by number of people', nojs='Turn on JavaScript to use this lookup, or'),
 'es': dict(
  pick='Elige una ciudad', city='Ciudad', wait_h='¿Está abierta la lista de la Sección 8 donde vives?',
  wait_p='Elige tu ciudad para ver su lista de la Sección 8, el teléfono y la fecha en que la revisamos.',
  move_h='¿Quién administra los vouchers adonde quiere ir?',
  move_p='Elija la ciudad adonde se muda. La lista de espera de allí no se le aplica cuando transfiere un voucher que ya usa.',
  inc_h='Consulta el límite de 2026 de tu ciudad', inc_p='Son los límites de HUD, vigentes desde el 1 de mayo de 2026.',
  size='Personas en tu hogar', inc='Ingreso anual antes de impuestos, de todos (opcional)',
  priv='Tu ingreso se queda en tu dispositivo. No lo vemos ni lo guardamos.',
  list='Lista de la Sección 8', checked='Última revisión', call='Teléfono', more='Detalles y cómo solicitar', more_m='Sobre esta autoridad de vivienda',
  missing='¿No aparece la ciudad?', pha='Busca la autoridad de vivienda en el directorio de HUD', hud='Busca cualquier condado en el sitio de HUD',
  eli='Límite de ingreso más bajo (al menos el 75% de los cupones nuevos va a este grupo)', vli='Límite normal de la Sección 8', li='Límite más alto (solo algunas familias)',
  r1='Estás por debajo del límite de ingreso más bajo. La mayoría de los cupones nuevos va a personas de este grupo.',
  r2='Estás por debajo del límite normal de la Sección 8, así que tu ingreso cumple.',
  r3='Estás por encima del límite normal pero por debajo del más alto. La mayoría de los solicitantes nuevos con este ingreso no califica, pero algunos sí, como las familias que ya tienen vivienda federal.',
  r4='Estás por encima de los límites de la Sección 8 en esta área. Otros programas de vivienda permiten ingresos más altos.',
  area='Área de HUD', tsum='Ver el límite normal de las 66 ciudades', tcap='Límite de ingreso normal de la Sección 8 (50% del ingreso medio del área), 2026, por número de personas', nojs='Activa JavaScript para usar esta búsqueda, o'),
}
PHA_URL = 'https://www.hud.gov/contactus/public-housing-contacts'
IL_URL = 'https://www.huduser.gov/portal/datasets/il.html'

CSS = ('.lookup{background:var(--color-bg-soft);border:2px solid var(--color-primary);border-radius:var(--radius);padding:20px;margin:24px 0}'
       '.lookup h2{margin:0 0 6px;font-size:1.3rem}.lk-fields{display:grid;gap:12px;margin:12px 0}'
       '.lk-fields label{display:block;font-weight:600;font-size:.95rem}'
       '.lk-fields select,.lk-fields input{display:block;width:100%;margin-top:4px;padding:11px;font:inherit;font-weight:400;font-size:1rem;'
       'color:var(--color-text);background:var(--color-bg);border:1px solid var(--color-text-muted);border-radius:8px}'
       '.lk-out p{margin:0 0 8px}.lk-out .lk-name{font-weight:700;margin-top:4px}.lk-out .lk-verdict{border-left:4px solid var(--color-primary);padding-left:12px}'
       '.lk-note{font-size:.9rem;margin:8px 0 0}.lookup-all{margin:20px 0}.lookup-all summary{cursor:pointer;font-weight:600;padding:8px 0}'
       '.lookup-all caption{text-align:left;padding:8px 0;font-size:.9rem}'
       '.data-table{width:100%;border-collapse:collapse;margin:16px 0}.data-table th,.data-table td{padding:8px;text-align:left;vertical-align:top;border-bottom:1px solid var(--color-border)}'
       '.lookup-all div{overflow-x:auto}.lookup-all table{font-size:.9rem}'
       '@media(max-width:520px){.lookup-all table{font-size:.76rem}.lookup-all th,.lookup-all td{padding:7px 3px}}')

def rows(lang):
    out = []
    for f in glob.glob('data/authorities/*.json'):
        d = json.load(open(f, encoding='utf-8')); w = d['waitlists']
        i = next((n for n, x in enumerate(w) if 'choice voucher' in x['program'].lower()), 0)
        src = d if lang == 'en' else d['es']
        strip = lambda s: html.unescape(re.sub(r'<[^>]+>', '', s))
        out.append(dict(s=d['slug'], c=f"{d['city']}, {d['state']}", n=strip(d['name']), p=d['phone'],
                        w=strip(src['waitlists'][i]['status']), u=src.get('updated') or d['updated']))
    return sorted(out, key=lambda r: r['c'])

JS = r'''(function(){var D=__DATA__,T=__T__,P=__P__,K='__KIND__',b=document.getElementById('lk-__KIND__'),
c=b.querySelector('.lk-city'),z=b.querySelector('.lk-size'),m=b.querySelector('.lk-inc'),o=b.querySelector('.lk-out'),sent={};
function el(t,x,p){var e=document.createElement(t);if(x)e.textContent=x;p.appendChild(e);return e}
function row(l,v){var p=el('p','',o);el('strong',l+': ',p);if(v)p.appendChild(document.createTextNode(v));return p}
function usd(n){return '$'+n.toLocaleString('en-US')}
function show(){o.textContent='';var r=D[c.value];if(!r)return;
el('p',K==='income'?r.c:r.n,o).className='lk-name';
if(K==='income'){var i=+z.value-1;row(T.vli,usd(r.v[i]));row(T.eli,usd(r.e[i]));row(T.li,usd(r.l[i]));
var y=parseFloat(m.value.replace(/[^0-9.]/g,''));if(y>=0){el('p',y<=r.e[i]?T.r1:y<=r.v[i]?T.r2:y<=r.l[i]?T.r3:T.r4,o).className='lk-verdict'}
row(T.area,r.a)}
else{if(K==='wait')row(T.list,r.w);var p=row(T.call,'');var a=el('a',r.p,p);a.href='tel:'+r.p.replace(/[^0-9]/g,'');if(K==='wait')row(T.checked,r.u)}
var q=el('p','',o),k=el('a',K==='move'?T.more_m:T.more,q);k.href=P+r.s;
if(!sent[r.s]&&typeof gtag==='function'){sent[r.s]=1;gtag('event','city_lookup',{lookup:K,city:r.c})}}
c.addEventListener('change',show);if(z)z.addEventListener('change',show);if(m)m.addEventListener('input',show);show();})();'''

def widget(kind, lang, prefix):
    t, data = T[lang], rows(lang)
    e = html.escape
    if kind == 'income':
        for r in data:
            a = LIMITS[r['s']]; r.update(a=a['area'], v=a['very_low'], e=a['extremely_low'], l=a['low'])
            for k in ('n', 'p', 'w', 'u'): del r[k]
    elif kind == 'move':
        for r in data: del r['w'], r['u']
    h, p = {'wait': (t['wait_h'], t['wait_p']), 'move': (t['move_h'], t['move_p']), 'income': (t['inc_h'], t['inc_p'])}[kind]
    opts = ''.join(f'<option value="{i}">{e(r["c"])}</option>' for i, r in enumerate(data))
    s = [f'        <style>{CSS}</style>', f'        <section class="lookup" id="lk-{kind}" aria-labelledby="lk-{kind}-h">',
         f'            <h2 id="lk-{kind}-h">{e(h, False)}</h2>', f'            <p>{e(p, False)}</p>', '            <div class="lk-fields">',
         f'                <label>{t["city"]}<select class="lk-city"><option value="">{t["pick"]}</option>{opts}</select></label>']
    if kind == 'income':
        s += [f'                <label>{t["size"]}<select class="lk-size">' + ''.join(f'<option>{n}</option>' for n in range(1, 9)) + '</select></label>',
              f'                <label>{t["inc"]}<input class="lk-inc" type="text" inputmode="numeric" autocomplete="off" placeholder="$"></label>']
    s += ['            </div>', '            <div class="lk-out" aria-live="polite"></div>']
    if kind == 'income': s.append(f'            <p class="lk-note">{e(t["priv"], False)}</p>')
    url, txt = (IL_URL, t['hud']) if kind == 'income' else (PHA_URL, t['pha'])
    s += [f'            <p class="lk-note">{t["missing"]} <a href="{url}" target="_blank" rel="noopener">{e(txt, False)}</a>.</p>', '        </section>']
    keys = {'income': ('vli', 'eli', 'li', 'r1', 'r2', 'r3', 'r4', 'area', 'more'), 'wait': ('list', 'call', 'checked', 'more'), 'move': ('call', 'more_m')}[kind]
    dump = lambda x: json.dumps(x, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    js = JS.replace('__T__', dump({k: t[k] for k in keys})).replace('__P__', dump(prefix)).replace('__KIND__', kind).replace('__DATA__', dump(data))
    return '\n'.join(s + [f'        <script>{js}</script>'])

def table(lang, prefix):
    t = T[lang]
    body = ''.join(f'\n                    <tr><td><a href="{prefix}{r["s"]}">{html.escape(r["c"])}</a></td>' +
                   ''.join(f'<td>${LIMITS[r["s"]]["very_low"][i]:,}</td>' for i in range(4)) + '</tr>' for r in rows(lang))
    return (f'        <details class="lookup-all">\n            <summary>{t["tsum"]}</summary>\n            <div><table class="data-table">\n'
            f'                <caption>{t["tcap"]}</caption>\n                <thead><tr><th>{t["city"]}</th><th>1</th><th>2</th><th>3</th><th>4</th></tr></thead>\n'
            f'                <tbody>{body}\n                </tbody>\n            </table></div>\n        </details>')

def main():
    stale = []
    for path, kind, lang, prefix in PAGES:
        src = open(path, 'rb').read().decode('utf-8'); crlf = '\r\n' in src; txt = src.replace('\r\n', '\n')
        a, b = f'<!-- lookup:{kind}:start -->', f'<!-- lookup:{kind}:end -->'
        assert txt.count(a) == 1 and txt.count(b) == 1, f'{path}: markers for {kind}'
        block = table(lang, prefix) if kind == 'income-table' else widget(kind, lang, prefix)
        new = txt[:txt.index(a) + len(a)] + '\n' + block + '\n        ' + txt[txt.index(b):]
        if new != txt:
            stale.append(f'{path} ({kind})')
            if '--check' not in sys.argv:
                open(path, 'wb').write((new.replace('\n', '\r\n') if crlf else new).encode('utf-8'))
    print(('out of date: ' if '--check' in sys.argv else 'updated: ') + (', '.join(stale) or 'none'))
    if stale and '--check' in sys.argv: sys.exit(1)

if __name__ == '__main__':
    main()
