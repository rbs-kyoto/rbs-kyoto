// rbs-kyoto Service Worker
// 既存のオフライン表示＋push通知に、静的ファイルキャッシュを統合したもの。
// 更新事故を避ける設計:
//   - HTML（ページ遷移）は network-first。新しいHTMLが常に優先され、
//     オフライン時だけキャッシュ／オフライン画面を出す
//   - ?v= 付き静的ファイルは cache-first（バージョンが変われば別URL）
//   - media画像は stale-while-revalidate（表示は速く、裏で更新）
//   - admin・accounts・api・POST等は一切キャッシュしない
//   - VERSION を上げると古いキャッシュを全部消す
const VERSION = "v3"; // ← SW自体や方針を変えたら上げる
const STATIC_CACHE = `rbs-static-${VERSION}`;
const PAGE_CACHE = `rbs-pages-${VERSION}`;
const MEDIA_CACHE = `rbs-media-${VERSION}`;
const CURRENT_CACHES = [STATIC_CACHE, PAGE_CACHE, MEDIA_CACHE];
const OFFLINE_URL = "/static/offline.html";

// オフラインでも開ける主要ページ
const PRECACHE_PAGES = ["/", "/festival/"];

self.addEventListener("install", (event) => {
    event.waitUntil(
        caches.open(PAGE_CACHE)
            .then((cache) => Promise.all([
                cache.add(OFFLINE_URL),
                ...PRECACHE_PAGES.map((page) => cache.add(page).catch(() => {})),
            ]))
            .then(() => self.skipWaiting()),
    );
});

self.addEventListener("activate", (event) => {
    event.waitUntil(
        caches.keys()
            .then((cacheNames) => Promise.all(
                cacheNames
                    .filter((cacheName) =>
                        /^(rbs-offline-|rbs-static-|rbs-pages-|rbs-media-)/.test(cacheName)
                        && !CURRENT_CACHES.includes(cacheName))
                    .map((cacheName) => caches.delete(cacheName)),
            ))
            .then(() => self.clients.claim()),
    );
});

self.addEventListener("push", (event) => {
    let payload = {};
    if (event.data) {
        try {
            payload = event.data.json();
        } catch {
            payload = { body: event.data.text() };
        }
    }

    event.waitUntil(
        self.registration.showNotification(payload.title || "rbs京都", {
            body: payload.body || "新しい通知があります。",
            icon: "/static/main/img/pwa-icon__PWA_ICON_SUFFIX__-192.png",
            badge: "/static/main/img/pwa-icon__PWA_ICON_SUFFIX__-72.png",
            data: { url: payload.url || "/" },
        }),
    );
});

self.addEventListener("notificationclick", (event) => {
    event.notification.close();
    const target = new URL(event.notification.data?.url || "/", self.location.origin);
    if (target.origin !== self.location.origin) {
        return;
    }
    event.waitUntil(
        self.clients.matchAll({ type: "window", includeUncontrolled: true })
            .then((clients) => {
                const client = clients.find((windowClient) => "focus" in windowClient);
                if (client) {
                    return client.navigate(target.href).then(() => client.focus());
                }
                return self.clients.openWindow(target.href);
            }),
    );
});

function isCacheableStatic(url) {
    return url.pathname.startsWith("/static/") && url.search.includes("v=");
}

function isMedia(url) {
    return url.pathname.startsWith("/media/");
}

function isExcluded(url, request) {
    return request.method !== "GET"
        || url.pathname.startsWith("/admin/")
        || url.pathname.startsWith("/accounts/")
        || url.pathname.includes("/api/");
}

self.addEventListener("fetch", (event) => {
    const url = new URL(event.request.url);
    if (url.origin !== self.location.origin || isExcluded(url, event.request)) {
        return; // ブラウザ既定の処理に任せる
    }

    // ページ遷移: network-first（オフライン時はキャッシュ→オフライン画面）
    if (event.request.mode === "navigate") {
        event.respondWith(
            fetch(event.request)
                .then((response) => {
                    if (response.ok) {
                        const copy = response.clone();
                        caches.open(PAGE_CACHE)
                            .then((cache) => cache.put(event.request, copy))
                            .catch(() => {});
                    }
                    return response;
                })
                .catch(async () => {
                    const cachedPage = await caches.match(event.request);
                    if (cachedPage) {
                        return cachedPage;
                    }
                    const offlinePage = await caches.match(OFFLINE_URL);
                    if (offlinePage) {
                        return offlinePage;
                    }
                    throw new Error("Offline fallback page is not available in cache.");
                }),
        );
        return;
    }

    // ?v= 付き静的ファイル: cache-first
    if (isCacheableStatic(url)) {
        event.respondWith(
            caches.match(event.request).then((hit) =>
                hit || fetch(event.request).then((response) => {
                    if (response.ok) {
                        const copy = response.clone();
                        caches.open(STATIC_CACHE)
                            .then((cache) => cache.put(event.request, copy))
                            .catch(() => {});
                    }
                    return response;
                }),
            ),
        );
        return;
    }

    // media画像: stale-while-revalidate
    if (isMedia(url)) {
        event.respondWith(
            caches.open(MEDIA_CACHE).then((cache) =>
                cache.match(event.request).then((hit) => {
                    const fetching = fetch(event.request).then((response) => {
                        if (response.ok) {
                            cache.put(event.request, response.clone()).catch(() => {});
                        }
                        return response;
                    }).catch(() => hit);
                    return hit || fetching;
                }),
            ),
        );
    }
});
