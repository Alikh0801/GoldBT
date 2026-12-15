// GoldBT: "Mənim əməliyyatlarım" bütün cihazlarda eyni olsun.
// POST { code, doc }: kod (ANALYZE_CODE) düzdürsə, cihazdakı əməliyyatlar serverdəki ilə birləşdirilir,
// nəticə saxlanır və cihaza qaytarılır. Kod olmadan heç nə oxunmur və yazılmır.
// Yaddaş: Vercel Blob (özəl, açarı BLOB_READ_WRITE_TOKEN yalnız serverdədir, brauzerə düşmür).

import { BlobPreconditionFailedError, get, put } from "@vercel/blob";
import { PATH, makeHandler } from "./_sync.js";

const store = {
  ready: () => Boolean(process.env.BLOB_READ_WRITE_TOKEN || process.env.BLOB_STORE_ID),
  async read() {
    // useCache: false — CDN-dəki köhnə nüsxə yox, ən son yazılan oxunsun.
    const r = await get(PATH, { access: "private", useCache: false });
    if (!r || r.statusCode !== 200) return null;
    return { doc: JSON.parse(await new Response(r.stream).text()), etag: r.blob.etag };
  },
  async write(doc, etag) {
    const opts = { access: "private", contentType: "application/json", addRandomSuffix: false, cacheControlMaxAge: 60 };
    // Fayl varsa: yalnız oxuduğumuzdan bəri dəyişməyibsə yazılır. Yoxdursa: yalnız hələ də yoxdursa yaradılır.
    await put(PATH, JSON.stringify(doc), etag ? { ...opts, ifMatch: etag } : { ...opts, allowOverwrite: false });
  },
  conflict: (err) => err instanceof BlobPreconditionFailedError || /exist/i.test(String(err && err.message)),
};

export default makeHandler(store);
