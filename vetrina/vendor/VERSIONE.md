# Librerie di terze parti della vetrina 3D

## Three.js 0.187.0 (licenza MIT, file `three/LICENSE`)

- Origine: registro npm ufficiale, `https://registry.npmjs.org/three/-/three-0.187.0.tgz`
- Tarball: sha1 `face29ee2de9bcc31a1b573a76f224e35e0b2894` (uguale allo `shasum` pubblicato dal registro),
  sha256 `ff540832ded0cfe919764d24a3d88f3e2a05f23303f876423e4f893841e90728`
- Scaricato il 03/12/2026 ed estratto senza Node né npm. Dal pacchetto sono copiati solo questi file, senza modifiche:

| File qui | File nel pacchetto | sha256 |
|---|---|---|
| `three/three.module.js` | `build/three.module.js` | `104f56145899722094556490d787aae0617cc2fc3382f31df02d724ea1aee341` |
| `three/three.core.js` | `build/three.core.js` | `613e370f76638fdef83926642bf256dc9615684922de1ce1f63a8583e5d78578` |
| `three/addons/loaders/GLTFLoader.js` | `examples/jsm/loaders/GLTFLoader.js` | `532ac726e120039acbcd6cf54328c57acbf7b438176afaa6951257126d11bff1` |
| `three/addons/utils/BufferGeometryUtils.js` | `examples/jsm/utils/BufferGeometryUtils.js` | `7bda2a8ba836b2bcf67cb938d4b9e1bb5d1b1bc616817103ed858c0b58296ce7` |
| `three/addons/utils/SkeletonUtils.js` | `examples/jsm/utils/SkeletonUtils.js` | `b1632a703206c3d830de9fcbe515696770d04b71a15ee6b50afa6d2c3298c86f` |
| `three/addons/controls/OrbitControls.js` | `examples/jsm/controls/OrbitControls.js` | `e7fca2fe9e7670a828af9b28084669a5909445b7f36f1f26cee9bf8f2961c32c` |
| `three/LICENSE` | `LICENSE` | `8b378ebe60e2fe500158cb0ac71cb5e8b7d92953c2abcc63a0eb90499653b5bc` |

La pagina `vetrina/index.html` li carica con una import map (`three` e `three/addons/`): nessun CDN, funziona offline.
Per aggiornare: scaricare il nuovo tarball dal registro, verificare lo shasum, sostituire gli stessi file e questa tabella.
