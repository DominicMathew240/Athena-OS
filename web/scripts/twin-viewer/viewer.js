/* Local model preview. Models and their embedded resources never leave this browser. */
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

const root = document.querySelector('[data-testid="twin-preview"]');
if (root) {
  const canvas = root.querySelector('#twin-model-canvas');
  const input = root.querySelector('#twin-file');
  const modelStatus = root.querySelector('#twin-model-status');
  const status = root.querySelector('#twin-status');
  const controls = ['twin-left', 'twin-right', 'twin-reset'].map(id => document.getElementById(id));
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(35, 2, 0.01, 10000);
  scene.add(new THREE.HemisphereLight(0xffffff, 0x7a8798, 2));
  const light = new THREE.DirectionalLight(0xffffff, 2);
  light.position.set(4, 6, 5); scene.add(light);
  let renderer, current, placeholderMaterial, angle = -0.65, generation = 0;
  const group = new THREE.Group(); scene.add(group);

  function dispose(object) {
    object.traverse(item => {
      item.geometry?.dispose();
      const materials = Array.isArray(item.material) ? item.material : [item.material];
      for (const material of materials) if (material) {
        for (const value of Object.values(material)) if (value?.isTexture) value.dispose();
        material.dispose();
      }
    });
  }
  function show(object) {
    if (current) { group.remove(current); dispose(current); }
    current = object;
    group.add(current);
    const bounds = new THREE.Box3().setFromObject(current);
    const size = bounds.getSize(new THREE.Vector3());
    const center = bounds.getCenter(new THREE.Vector3());
    const max = Math.max(size.x, size.y, size.z);
    if (!Number.isFinite(max) || max <= 0 || !Number.isFinite(center.x + center.y + center.z)) throw new Error('Model has no visible geometry.');
    current.position.sub(center);
    // Frame the bounding sphere even when a deep model rotates toward the camera.
    const radius = size.length() / 2;
    const distance = radius / Math.sin(THREE.MathUtils.degToRad(camera.fov / 2)) * 1.1;
    camera.near = Math.max(distance / 1000, 0.001); camera.far = distance * 100;
    camera.position.set(0, distance * 0.3, distance); camera.lookAt(0, 0, 0); camera.updateProjectionMatrix();
    group.rotation.y = angle;
    renderer.render(scene, camera);
  }
  function placeholder() {
    const object = new THREE.Group();
    const material = new THREE.MeshBasicMaterial({ color: getComputedStyle(document.documentElement).getPropertyValue('--c-text').trim(), wireframe: true });
    placeholderMaterial = material;
    for (const [x,y,w,h,d] of [[0,-0.9,3.8,0.25,1.6],[-0.9,0,1,1.6,0.9],[0.9,-0.25,1.2,1.1,0.8]]) {
      const mesh = new THREE.Mesh(new THREE.BoxGeometry(w,h,d), material);
      mesh.position.set(x,y,0); object.add(mesh);
    }
    show(object);
  }
  function initialize() {
    if (renderer) return true;
    try {
      renderer = new THREE.WebGLRenderer({canvas, alpha:true, antialias:true, preserveDrawingBuffer:true});
      renderer.setSize(720, 360, false);
      placeholder();
      return true;
    } catch (_) {
      modelStatus.textContent = '3D preview is unavailable in this browser.';
      input.disabled = true; controls.forEach(button => { button.disabled = true; });
      return false;
    }
  }
  function inspect(buffer, filename) {
    let doc;
    if (filename.toLowerCase().endsWith('.gltf')) {
      doc = JSON.parse(new TextDecoder().decode(buffer));
    } else if (filename.toLowerCase().endsWith('.glb')) {
      const view = new DataView(buffer);
      if (view.byteLength < 20 || view.getUint32(0, true) !== 0x46546c67 || view.getUint32(4, true) !== 2 || view.getUint32(8, true) !== view.byteLength || view.getUint32(16, true) !== 0x4e4f534a) throw new Error('Invalid GLB.');
      const length = view.getUint32(12, true);
      if (length > view.byteLength - 20) throw new Error('Invalid GLB.');
      doc = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 20, length)).trim());
    } else throw new Error('Choose a GLB or glTF file.');
    for (const resource of [...(doc.buffers || []), ...(doc.images || [])]) {
      if (resource.uri && !resource.uri.startsWith('data:')) throw new Error('External model resources are not supported.');
    }
    if ((doc.extensionsRequired || []).some(ext => /draco|meshopt|basisu/i.test(ext))) throw new Error('Compressed model extensions are not supported.');
  }
  root.addEventListener('toggle', () => { if (root.open) initialize(); });
  input.addEventListener('change', async () => {
    const file = input.files[0];
    const request = ++generation;
    if (!file || !initialize()) return;
    modelStatus.className = 'a-help';
    modelStatus.textContent = 'Loading local model…';
    try {
      if (file.size > 50 * 1024 * 1024) throw new Error('The file exceeds 50 MB.');
      const buffer = await file.arrayBuffer();
      inspect(buffer, file.name);
      const manager = new THREE.LoadingManager();
      manager.setURLModifier(url => {
        if (!url.startsWith('data:') && !url.startsWith('blob:')) throw new Error('External model resources are not supported.');
        return url;
      });
      const model = await new GLTFLoader(manager).parseAsync(buffer, '');
      if (request !== generation) { dispose(model.scene); return; }
      angle = -0.65;
      show(model.scene);
      placeholderMaterial = null;
      modelStatus.textContent = `Loaded local model: ${file.name}`;
      status.textContent = 'Local model only. No data source connected.';
    } catch (_) {
      if (request !== generation) return;
      placeholder();
      modelStatus.className = 'a-error';
      modelStatus.textContent = 'Could not load the selected model. Use a valid self-contained GLB or glTF file under 50 MB.';
      status.textContent = 'Showing illustrative placeholder. No data source connected.';
    }
    input.value = '';
  });
  function turn(value, reset = false) {
    if (!initialize()) return;
    angle = reset ? -0.65 : angle + value;
    group.rotation.y = angle;
    renderer.render(scene, camera);
    status.textContent = reset ? 'View reset. No data source connected.' : 'View rotated. No data source connected.';
  }
  controls[0].addEventListener('click', () => turn(-Math.PI / 8));
  controls[1].addEventListener('click', () => turn(Math.PI / 8));
  controls[2].addEventListener('click', () => turn(0, true));
  new MutationObserver(() => {
    if (renderer && placeholderMaterial) {
      placeholderMaterial.color.set(getComputedStyle(document.documentElement).getPropertyValue('--c-text').trim());
      renderer.render(scene, camera);
    }
  }).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
}
