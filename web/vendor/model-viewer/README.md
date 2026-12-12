# model-viewer 4.0.0 (copia local)

`model-viewer.min.js` es `dist/model-viewer.min.js` del paquete npm
[`@google/model-viewer@4.0.0`](https://www.npmjs.com/package/@google/model-viewer/v/4.0.0),
sin cambios. `web/gateway.py` lo sirve en `/vendor/model-viewer/model-viewer.min.js`,
así que el visor 3D funciona sin red.

| | |
|---|---|
| Paquete | `https://registry.npmjs.org/@google/model-viewer/-/model-viewer-4.0.0.tgz` |
| Integridad del paquete (npm) | `sha512-hf4mixP178gGtvWQq97a0uULr7k98BwJGRU3lvt12XnurOdLmZA/RPdW4tPsINNNQxZvmvQsjud4lZWre6WGNw==` |
| SHA-256 de `model-viewer.min.js` | `774edda21e1be2a0934e460ca5943af1fe3f88da130a9f98bd6a9d611576cacf` (el mismo archivo que servía el CDN, `ajax.googleapis.com/ajax/libs/model-viewer/4.0.0/`) |
| Licencia | Apache-2.0 (`LICENSE`, la del paquete) |

El archivo incluye three.js (MIT), lit (BSD-3-Clause) y fflate (MIT); sus avisos
`@license` siguen dentro del propio archivo.

Solo pide recursos a la red para modelos comprimidos con Draco, KTX2 o meshopt
(decodificadores en `www.gstatic.com`). El `.glb` que exporta `build_house.py` no usa
ninguno.

Para cambiar de versión:

```bash
v=4.0.0
curl -fsSLO https://registry.npmjs.org/@google/model-viewer/-/model-viewer-$v.tgz
tar xzf model-viewer-$v.tgz package/dist/model-viewer.min.js package/LICENSE
cp package/dist/model-viewer.min.js package/LICENSE web/vendor/model-viewer/
```

y actualizar esta tabla.
