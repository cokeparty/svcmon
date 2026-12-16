// 파이썬 서버 API. POST에는 X-Darkfish 헤더가 필요하다(다른 사이트가 몰래 부르는 것을 막음).
export class Locked extends Error {}

export async function api(method, path, body) {
  const res = await fetch(path, {
    method,
    headers: { 'Content-Type': 'application/json', 'X-Darkfish': '1' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (res.status === 423) {
    window.dispatchEvent(new Event('darkfish-locked'));
    throw new Locked(data.error);
  }
  if (!res.ok) {
    const e = new Error(data.error || `요청 실패 (${res.status})`);
    e.data = data;
    throw e;
  }
  return data;
}

export const fmtTime = (ts) => {
  if (!ts) return '';
  const d = new Date(ts * 1000), z = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${z(d.getMonth() + 1)}-${z(d.getDate())} ${z(d.getHours())}:${z(d.getMinutes())}`;
};
export const fmtShort = (ts) => {
  if (!ts) return '';
  const d = new Date(ts * 1000);
  const z = (n) => String(n).padStart(2, '0');
  return `${z(d.getMonth() + 1)}-${z(d.getDate())} ${z(d.getHours())}:${z(d.getMinutes())}`;
};
export const fmtHM = (ts) => {
  if (!ts) return '';
  const d = new Date(ts * 1000);
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
};
