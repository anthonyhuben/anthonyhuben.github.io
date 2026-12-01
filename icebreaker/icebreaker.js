"use strict";

(() => {
    const surface = document.getElementById("glcanvas");
    const status = document.getElementById("loading");
    const decode = new TextDecoder();
    const encode = new TextEncoder();
    const namespace = "icebreaker-rust:";
    const read = (address, length) => decode.decode(new Uint8Array(wasm_memory.buffer, address, length));
    let audio;
    surface.addEventListener("contextmenu", (event) => event.preventDefault());

    function unlockAudio() {
        const WebAudio = window.AudioContext || window.webkitAudioContext;
        if (WebAudio && !audio) audio = new WebAudio();
        if (audio?.state === "suspended") audio.resume().catch(() => {});
    }
    surface.addEventListener("pointerdown", unlockAudio);
    window.addEventListener("keydown", unlockAudio);

    const cues = [
        [440, 620, 0.12, 0.13, "sine"],
        [610, 730, 0.08, 0.08, "sine"],
        [175, 55, 0.25, 0.20, "triangle"],
        [490, 880, 0.30, 0.15, "sine"],
        [520, 985, 0.58, 0.18, "sine"],
        [260, 85, 0.50, 0.16, "triangle"],
    ];

    Object.assign(importObject.env, {
        sapp_set_fullscreen(enabled) {
            const operation = enabled ? surface.requestFullscreen?.() :
                (document.fullscreenElement ? document.exitFullscreen() : undefined);
            operation?.catch(() => {});
        },
        ib_load(key, keyLength, output, capacity) {
            try {
                const value = localStorage.getItem(namespace + read(key, keyLength));
                if (value === null) return -1;
                const bytes = encode.encode(value);
                if (bytes.length > capacity) return -1;
                new Uint8Array(wasm_memory.buffer, output, bytes.length).set(bytes);
                return bytes.length;
            } catch {
                return -1;
            }
        },
        ib_store(key, keyLength, input, length) {
            try {
                localStorage.setItem(namespace + read(key, keyLength), read(input, length));
            } catch {
                // A browser can disable local storage. The current session remains playable.
            }
        },
        ib_audio(index) {
            if (!audio || audio.state !== "running" || !cues[index]) return;
            const [from, to, duration, peak, waveform] = cues[index];
            const voice = audio.createOscillator();
            const envelope = audio.createGain();
            const now = audio.currentTime;
            voice.type = waveform;
            voice.frequency.setValueAtTime(from, now);
            voice.frequency.linearRampToValueAtTime(to, now + duration);
            envelope.gain.setValueAtTime(0.001, now);
            envelope.gain.linearRampToValueAtTime(peak, now + 0.01);
            envelope.gain.exponentialRampToValueAtTime(0.001, now + duration);
            voice.connect(envelope).connect(audio.destination);
            voice.start(now);
            voice.stop(now + duration);
        },
    });

    async function start() {
        const response = await fetch("icebreaker.wasm");
        if (!response.ok) throw new Error("The game file could not be loaded.");
        // Use an ArrayBuffer so static hosts can serve the file as a generic binary.
        const { instance } = await WebAssembly.instantiate(await response.arrayBuffer(), importObject);
        wasm_exports = instance.exports;
        wasm_memory = wasm_exports.memory;
        if (wasm_exports.crate_version() !== version) throw new Error("Mismatched game and WebGL runtime.");
        wasm_exports.main();
        status.hidden = true;
    }

    start().catch((error) => {
        status.textContent = "Icebreaker could not start. Check that the game is served over HTTP and WebGL is available.";
        console.error(error);
    });
})();
