// ロゴSVGをThree.jsで押し出して、厚みのある立体として描く。
// Three.js本体はCDNではなく静的ファイルとして同梱する（学校のフィルタ対策）。

async function initLogo3d(stage) {
    const image = stage.querySelector("img");
    if (!image) {
        return;
    }
    try {
        const [THREE, { SVGLoader }, { RoomEnvironment }, svgText] = await Promise.all([
            import("./vendor/three.module.js"),
            import("./vendor/SVGLoader.js"),
            import("./vendor/RoomEnvironment.js"),
            fetch(image.src).then((response) => {
                if (!response.ok) {
                    throw new Error(`Logo request failed: ${response.status}`);
                }
                return response.text();
            }),
        ]);
        runThreeLogo(stage, image, THREE, SVGLoader, RoomEnvironment, svgText);
    } catch (error) {
        // 失敗したら平面のロゴ画像のままにする。
        console.error("The 3D logo could not be initialized.", error);
    }
}

function grainMaterial(THREE, color) {
    // 明るい背景の上でも色が透けて見えるよう、彩度を上げて少し濃くする。
    const hsl = {};
    color.getHSL(hsl);
    color.setHSL(hsl.h, Math.min(hsl.s * 1.45, 1), hsl.l * 0.92);
    const material = new THREE.MeshPhysicalMaterial({
        color,
        roughness: 0.3,
        metalness: 0,
        clearcoat: 0.35,
        clearcoatRoughness: 0.55,
        sheen: 0.8,
        sheenRoughness: 0.6,
        sheenColor: new THREE.Color(color).lerp(new THREE.Color(0xffffff), 0.35),
        transparent: true,
        opacity: 0.78,
        emissive: new THREE.Color(color).multiplyScalar(0.12),
        envMapIntensity: 0.4,
    });
    // 細かく密な多色の粒で色自体を分解する（リソグラフのような質感）。
    material.onBeforeCompile = (shader) => {
        shader.vertexShader = shader.vertexShader
            .replace("#include <common>", "#include <common>\nvarying vec3 vObjectPosition;")
            .replace("#include <begin_vertex>", "#include <begin_vertex>\nvObjectPosition = position;");
        shader.fragmentShader = shader.fragmentShader
            .replace(
                "#include <common>",
                `#include <common>
                varying vec3 vObjectPosition;
                float grainHash(vec3 point) {
                    return fract(sin(dot(point, vec3(12.9898, 78.233, 37.719))) * 43758.5453);
                }`
            )
            .replace(
                "#include <color_fragment>",
                `#include <color_fragment>
                {
                    vec3 grainCell = floor(vObjectPosition * 3.0);
                    vec3 grain = vec3(
                        grainHash(grainCell),
                        grainHash(grainCell + vec3(17.0, 3.0, 11.0)),
                        grainHash(grainCell + vec3(5.0, 23.0, 7.0))
                    );
                    diffuseColor.rgb *= 0.95 + 0.10 * grain;
                    diffuseColor.rgb += (grain - 0.5) * 0.015;
                }`
            );
    };
    return material;
}

function runThreeLogo(stage, image, THREE, SVGLoader, RoomEnvironment, svgText) {
    const renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 0.62;
    renderer.domElement.className = "about-logo-canvas";
    renderer.domElement.setAttribute("aria-hidden", "true");

    const scene = new THREE.Scene();
    const pmrem = new THREE.PMREMGenerator(renderer);
    scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;

    const camera = new THREE.PerspectiveCamera(36, 1, 0.1, 20);
    camera.position.set(0, 0, 3.4);

    const keyLight = new THREE.DirectionalLight(0xffffff, 0.9);
    keyLight.position.set(-2.2, 2.6, 3);
    scene.add(keyLight);
    const rimLight = new THREE.DirectionalLight(0xdfeaff, 0.7);
    rimLight.position.set(2.4, -1.2, -2);
    scene.add(rimLight);

    const group = new THREE.Group();
    const paths = new SVGLoader().parse(svgText).paths;
    for (const path of paths) {
        const fill = path.userData?.style?.fill;
        if (!fill || fill === "none") {
            continue;
        }
        const material = grainMaterial(THREE, new THREE.Color(fill));
        for (const shape of path.toShapes()) {
            const geometry = new THREE.ExtrudeGeometry(shape, {
                depth: 12,
                bevelEnabled: true,
                bevelThickness: 3.5,
                bevelSize: 2,
                bevelSegments: 6,
                curveSegments: 24,
            });
            group.add(new THREE.Mesh(geometry, material));
        }
    }
    if (group.children.length === 0) {
        throw new Error("No logo shapes were found.");
    }

    // SVG座標（y下向き）を画面座標へ合わせ、中心に置いて大きさを揃える。
    const box = new THREE.Box3().setFromObject(group);
    const center = box.getCenter(new THREE.Vector3());
    const size = box.getSize(new THREE.Vector3());
    const scale = 1.8 / Math.max(size.x, size.y);
    group.children.forEach((mesh) => {
        mesh.geometry.translate(-center.x, -center.y, -center.z);
    });
    group.scale.set(scale, -scale, scale);
    scene.add(group);

    stage.appendChild(renderer.domElement);
    image.hidden = true;

    const resize = () => {
        const width = stage.clientWidth || 1;
        const height = stage.clientHeight || 1;
        renderer.setSize(width, height, false);
        camera.aspect = width / height;
        camera.updateProjectionMatrix();
    };
    resize();
    new ResizeObserver(resize).observe(stage);

    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let targetX = 0;
    let targetY = 0;
    if (!reducedMotion) {
        window.addEventListener("pointermove", (event) => {
            targetY = (event.clientX / window.innerWidth - 0.5) * 0.35;
            targetX = (event.clientY / window.innerHeight - 0.5) * 0.28;
        });
    }

    const start = performance.now();
    const animate = (now) => {
        requestAnimationFrame(animate);
        if (!stage.closest("[data-about-screen]")?.classList.contains("is-active")) {
            return;
        }
        const elapsed = now - start;
        let entranceY = 0;
        if (!reducedMotion && elapsed < 1100) {
            const progress = elapsed / 1100;
            const eased = 1 - Math.pow(1 - progress, 3);
            entranceY = -Math.PI * (1 - eased);
        }
        group.rotation.y += (targetY + entranceY - group.rotation.y) * 0.08;
        group.rotation.x += (targetX - group.rotation.x) * 0.08;
        renderer.render(scene, camera);
    };
    requestAnimationFrame(animate);
}


function initAboutPage() {
    const page = document.querySelector(".about-page");
    const screens = [...document.querySelectorAll("[data-about-screen]")];
    const paginationButtons = [...document.querySelectorAll("[data-screen-target]")];

    if (!(page instanceof HTMLElement) || screens.length === 0 || screens.length !== paginationButtons.length) {
        console.error("The about page screen navigation could not be initialized.");
        return;
    }

    let activeIndex = 0;
    let isSwitching = false;
    let touchStartY = null;

    const setActiveScreen = (nextIndex) => {
        const boundedIndex = Math.max(0, Math.min(screens.length - 1, nextIndex));
        if (boundedIndex === activeIndex) {
            return;
        }

        activeIndex = boundedIndex;
        screens.forEach((screen, index) => {
            screen.classList.toggle("is-active", index === activeIndex);
            screen.classList.toggle("is-before", index < activeIndex);
            screen.setAttribute("aria-hidden", String(index !== activeIndex));
            screen.inert = index !== activeIndex;
        });
        paginationButtons.forEach((button, index) => {
            if (index === activeIndex) {
                button.setAttribute("aria-current", "step");
            } else {
                button.removeAttribute("aria-current");
            }
        });
    };

    const moveScreen = (direction) => {
        if (isSwitching) {
            return;
        }

        const nextIndex = Math.max(0, Math.min(screens.length - 1, activeIndex + direction));
        if (nextIndex === activeIndex) {
            return;
        }

        isSwitching = true;
        setActiveScreen(nextIndex);
        window.setTimeout(() => {
            isSwitching = false;
        }, 650);
    };

    page.classList.add("has-screen-switching");
    screens.forEach((screen, index) => {
        screen.classList.toggle("is-active", index === activeIndex);
        screen.setAttribute("aria-hidden", String(index !== activeIndex));
        screen.inert = index !== activeIndex;
    });

    page.addEventListener("wheel", (event) => {
        if (event.ctrlKey || Math.abs(event.deltaY) < 8) {
            return;
        }

        event.preventDefault();
        moveScreen(event.deltaY > 0 ? 1 : -1);
    }, { passive: false });

    page.addEventListener("touchstart", (event) => {
        touchStartY = event.touches[0]?.clientY ?? null;
    }, { passive: true });

    page.addEventListener("touchend", (event) => {
        const touchEndY = event.changedTouches[0]?.clientY;
        if (touchStartY !== null && touchEndY !== undefined) {
            const distance = touchStartY - touchEndY;
            if (Math.abs(distance) > 45) {
                moveScreen(distance > 0 ? 1 : -1);
            }
        }
        touchStartY = null;
    }, { passive: true });

    document.addEventListener("keydown", (event) => {
        const target = event.target;
        if (
            !(target instanceof HTMLElement)
            || target.isContentEditable
            || target.closest("a, button, input, select, textarea")
        ) {
            return;
        }

        if (["ArrowDown", "PageDown", " "].includes(event.key)) {
            event.preventDefault();
            moveScreen(1);
        } else if (["ArrowUp", "PageUp"].includes(event.key)) {
            event.preventDefault();
            moveScreen(-1);
        }
    });

    paginationButtons.forEach((button, index) => {
        button.addEventListener("click", () => {
            isSwitching = false;
            setActiveScreen(index);
        });
    });

    const logoStage = document.querySelector("[data-logo-stage]");
    if (!(logoStage instanceof HTMLElement)) {
        console.error("The about page logo interaction could not be initialized.");
        return;
    }

    initLogo3d(logoStage);


    const unlockForm = document.querySelector("[data-superuser-unlock-form]");
    if (unlockForm instanceof HTMLFormElement) {
        let logoClicks = 0;
        let clickResetTimer;

        logoStage.addEventListener("click", async () => {
            logoClicks += 1;
            window.clearTimeout(clickResetTimer);
            clickResetTimer = window.setTimeout(() => {
                logoClicks = 0;
            }, 2500);

            if (logoClicks < 5) {
                return;
            }

            logoClicks = 0;
            window.clearTimeout(clickResetTimer);
            const password = window.prompt("スーパーユーザー昇格パスワードを入力してください。");
            if (password === null || password.length === 0) {
                return;
            }

            const formData = new FormData(unlockForm);
            formData.set("password", password);

            try {
                const response = await fetch(unlockForm.action, {
                    method: "POST",
                    body: formData,
                    headers: { "X-Requested-With": "XMLHttpRequest" },
                    credentials: "same-origin",
                });
                const result = await response.json();
                window.alert(result.message);
                if (response.ok && result.ok) {
                    window.location.reload();
                }
            } catch (error) {
                console.error("Superuser promotion could not be completed.", error);
                window.alert("権限の確認に失敗しました。時間をおいて、もう一度お試しください。");
            }
        });
    }
}

if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initAboutPage);
} else {
    initAboutPage();
}
