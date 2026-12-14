/**
 * Cloudflare Pages Function: Ask form (POST /api/ask)
 *
 * Replaces Web3Forms (Dec 2026). Web3Forms put questions@waythroughproject.com
 * on its suppression list after Nov 8, 2026 and kept answering "success" while
 * dropping every question. This handler does two independent things so a
 * question is never lost silently:
 *
 *   1. Saves the question in KV (binding QUESTIONS), key "q:<ISO time>:<id>".
 *   2. Emails it to questions@waythroughproject.com through Cloudflare Email
 *      Service (REST API). On the Workers Free plan Email Sending only delivers
 *      to verified destination addresses, which is all we need.
 *
 * The visitor sees success if EITHER step worked; if both fail they see the
 * error box (which offers the mailto fallback).
 *
 * Bindings / settings (Cloudflare Pages project, Settings > Variables and Secrets / Bindings):
 *   QUESTIONS            KV namespace binding
 *   EMAIL_API_TOKEN      secret: API token with "Email Sending: Edit" (Matt creates it)
 *   CF_ACCOUNT_ID        plain variable (optional; falls back to the constant below)
 *
 * Reading saved questions: Cloudflare dashboard > Storage & databases > KV >
 * waythrough-questions, or `wrangler kv key list --namespace-id <id>`.
 */

const ACCOUNT_ID = 'eed79e7e53a3e7bf6f91d9264bf6a5ae';
const TO = 'questions@waythroughproject.com';
// Sending is onboarded on the notify. subdomain only (its own SPF/DKIM/DMARC),
// so the main domain's Google Workspace mail settings are untouched.
const FROM = { address: 'ask@notify.waythroughproject.com', name: 'Waythrough Ask Form' };
const SUBJECT = 'New question from Waythrough Project';
const ALLOWED_ORIGINS = ['https://waythroughproject.com', 'https://www.waythroughproject.com'];
const MAX_MESSAGE = 5000;
const RATE_LIMIT = 5; // submissions per IP per 10 minutes

const json = (obj, status = 200) =>
    new Response(JSON.stringify(obj), {
        status,
        headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' },
    });

const clean = (v, max) => (typeof v === 'string' ? v.replace(/\u0000/g, '').trim().slice(0, max) : '');

function originAllowed(request) {
    const origin = request.headers.get('Origin');
    if (!origin) return true; // same-origin form posts from some browsers omit it
    if (ALLOWED_ORIGINS.includes(origin)) return true;
    // Cloudflare Pages preview deployments
    try {
        const h = new URL(origin).hostname;
        return h === 'waythrough-project.pages.dev' || h.endsWith('.waythrough-project.pages.dev');
    } catch (_e) {
        return false;
    }
}

async function readBody(request) {
    const type = request.headers.get('Content-Type') || '';
    if (type.includes('application/json')) return await request.json();
    const form = await request.formData();
    return Object.fromEntries(form);
}

async function rateLimited(kv, ip) {
    if (!kv || !ip) return false;
    const key = `rl:${ip}`;
    const n = parseInt((await kv.get(key)) || '0', 10);
    if (n >= RATE_LIMIT) return true;
    await kv.put(key, String(n + 1), { expirationTtl: 600 });
    return false;
}

// Each subject carries the start of the question, so Gmail doesn't thread different
// people's questions together (a reply could otherwise go to the wrong person).
function subjectFor(q) {
    const words = q.message.replace(/\s+/g, ' ').trim();
    const start = words.length > 60 ? `${words.slice(0, 57).trim()}...` : words;
    return `${SUBJECT}${q.lang === 'es' ? ' (ES)' : ''}: ${start}`;
}

async function sendEmail(env, q) {
    const token = env.EMAIL_API_TOKEN;
    if (!token) return { ok: false, error: 'EMAIL_API_TOKEN not set' };
    const account = env.CF_ACCOUNT_ID || ACCOUNT_ID;
    const lines = [
        `Question (${q.lang === 'es' ? 'Spanish page' : 'English page'}):`,
        '',
        q.message,
        '',
        `Name: ${q.name || '(not given)'}`,
        `Email: ${q.email || '(not given)'}`,
        `Page: ${q.page || '(unknown)'}`,
        `Country: ${q.country || '?'}`,
        `Received: ${q.ts}`,
        `Saved as: ${q.id}`,
    ];
    const body = {
        to: TO,
        from: FROM,
        subject: subjectFor(q),
        text: lines.join('\n'),
    };
    if (q.email) body.reply_to = q.email;
    try {
        const r = await fetch(`https://api.cloudflare.com/client/v4/accounts/${account}/email/sending/send`, {
            method: 'POST',
            headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
        });
        const data = await r.json().catch(() => ({}));
        if (!r.ok || data.success === false) {
            return { ok: false, error: `HTTP ${r.status} ${JSON.stringify(data.errors || data).slice(0, 300)}` };
        }
        const res = data.result || {};
        if ((res.permanent_bounces || []).length) return { ok: false, error: 'permanent bounce' };
        return { ok: true };
    } catch (e) {
        return { ok: false, error: String(e).slice(0, 300) };
    }
}

export async function onRequestPost(context) {
    const { request, env } = context;
    if (!originAllowed(request)) return json({ success: false, message: 'Bad origin' }, 403);

    let data;
    try {
        data = await readBody(request);
    } catch (_e) {
        return json({ success: false, message: 'Bad request' }, 400);
    }

    // Honeypot: bots tick the hidden box. Pretend it worked.
    if (data.botcheck) return json({ success: true });

    const message = clean(data.message, MAX_MESSAGE);
    if (message.length < 5) return json({ success: false, message: 'Please write your question.' }, 400);
    let email = clean(data.email, 200);
    if (email && !/^[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+$/.test(email)) email = '';

    const ip = request.headers.get('CF-Connecting-IP') || '';
    if (await rateLimited(env.QUESTIONS, ip)) {
        return json({ success: false, message: 'Too many submissions. Please wait a few minutes.' }, 429);
    }

    const ts = new Date().toISOString();
    const q = {
        id: `q:${ts}:${crypto.randomUUID().slice(0, 8)}`,
        ts,
        lang: data.lang === 'es' ? 'es' : 'en',
        message,
        name: clean(data.name, 100),
        email,
        page: clean(data.page, 200),
        country: (request.cf && request.cf.country) || '',
    };

    let saved = false;
    if (env.QUESTIONS) {
        try {
            await env.QUESTIONS.put(q.id, JSON.stringify(q));
            saved = true;
        } catch (_e) {
            saved = false;
        }
    }

    const mail = await sendEmail(env, q);

    if (env.QUESTIONS && saved) {
        // Record delivery status next to the question (best effort).
        try {
            await env.QUESTIONS.put(q.id, JSON.stringify({ ...q, emailed: mail.ok, email_error: mail.error || null }));
        } catch (_e) { /* keep the first copy */ }
    }

    if (saved || mail.ok) return json({ success: true });
    return json({ success: false, message: 'Could not save your question.' }, 500);
}

export async function onRequest(context) {
    if (context.request.method === 'POST') return onRequestPost(context);
    return json({ success: false, message: 'Method not allowed' }, 405);
}
