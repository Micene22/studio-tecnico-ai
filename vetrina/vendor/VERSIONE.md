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
| `three/addons/environments/RoomEnvironment.js` | `examples/jsm/environments/RoomEnvironment.js` | `55f466192cc84298755a424c5e040345006b2ee1455589b3b54126c2ea4123f4` |
| `three/addons/math/SimplexNoise.js` | `examples/jsm/math/SimplexNoise.js` | `4b1455617135e6b477de76244de07547d95570643379b72f4758e50161b06072` |
| `three/addons/postprocessing/EffectComposer.js` | `examples/jsm/postprocessing/EffectComposer.js` | `4e079a5886152d7e529a59aef644e968ab4d32c6a33ce016b36bf29b2eac26f7` |
| `three/addons/postprocessing/GTAOPass.js` | `examples/jsm/postprocessing/GTAOPass.js` | `78f278563029f53a97c662bf9bcc5bf89b12b3e9ab2b80270dbb53c2d0a81162` |
| `three/addons/postprocessing/MaskPass.js` | `examples/jsm/postprocessing/MaskPass.js` | `7cd08eee9d5d6f5578beaddbdcbe9c384f6873810af27f22ab7db3ceeb127aa3` |
| `three/addons/postprocessing/OutlinePass.js` | `examples/jsm/postprocessing/OutlinePass.js` | `8eb486b1436432cf6f080c4a55b027f6d56b3ea66a9735c140a8be986107667b` |
| `three/addons/postprocessing/OutputPass.js` | `examples/jsm/postprocessing/OutputPass.js` | `02e4a261af34de71338185e9e87f0cbe5cba9115608d984363e1269dec1d2272` |
| `three/addons/postprocessing/Pass.js` | `examples/jsm/postprocessing/Pass.js` | `444b409c235ead986893c472e720da1b779a56985c7d10b279c7944b52bd61c5` |
| `three/addons/postprocessing/RenderPass.js` | `examples/jsm/postprocessing/RenderPass.js` | `817f6c3cdcd0fd41515d112359ea0532568eefb5aabd3b33903957ebca1b8a6a` |
| `three/addons/postprocessing/ShaderPass.js` | `examples/jsm/postprocessing/ShaderPass.js` | `e2500a5913b26bbf5148ceaae644c6edcff06a18b01494ee37bf856353d2ab9d` |
| `three/addons/postprocessing/UnrealBloomPass.js` | `examples/jsm/postprocessing/UnrealBloomPass.js` | `ba8f2fcadfa6588384c9473498f974d81d120f02f0e63a0e59c265202a006b5a` |
| `three/addons/shaders/CopyShader.js` | `examples/jsm/shaders/CopyShader.js` | `a33057d5ac91c43304c186ac0e8816e62bb2ed471d3a00ff3018dfd5c0389718` |
| `three/addons/shaders/GTAOShader.js` | `examples/jsm/shaders/GTAOShader.js` | `f7663d7726e884cee748d9b86ddc7416a99f81a181342cfbaa0845d993ea09cc` |
| `three/addons/shaders/LuminosityHighPassShader.js` | `examples/jsm/shaders/LuminosityHighPassShader.js` | `5044f780b6e6cf863947f64c36fe1587132f7fbe395ada863cd1e5f0388dcf1e` |
| `three/addons/shaders/OutputShader.js` | `examples/jsm/shaders/OutputShader.js` | `353479f77a8d7e2629d49ccac9fc2f5dbfdda5442e0adf867b00377a2fcb0cb2` |
| `three/addons/shaders/PoissonDenoiseShader.js` | `examples/jsm/shaders/PoissonDenoiseShader.js` | `b07ccfcdcd74f83cffd6d48834b18873545806421204a4d75143bd09756bc92d` |
| `three/LICENSE` | `LICENSE` | `8b378ebe60e2fe500158cb0ac71cb5e8b7d92953c2abcc63a0eb90499653b5bc` |

La pagina `vetrina/index.html` li carica con una import map (`three` e `three/addons/`): nessun CDN, funziona offline.
Per aggiornare: scaricare il nuovo tarball dal registro, verificare lo shasum, sostituire gli stessi file e questa tabella.
