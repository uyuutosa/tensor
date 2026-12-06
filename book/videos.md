# Demo videos

Narrated screen recordings of LyX documents that the compiler checks and runs. On the left of each recording is the document in LyX; on the right, or below, is what happens when it is saved: `lyx-export/lyx_to_tex.py` translates the equations to C++, the compiler checks their indices, and with `--program` the document runs. The documents are the case studies of the preprint *Eight Papers That Run* ([`paper/split/cases/`](https://github.com/uyuutosa/tensor/tree/main/paper/split/cases), with the documents and data in [`paper/v3/cases/`](https://github.com/uyuutosa/tensor/tree/main/paper/v3/cases)).

The files are also attached to the [`demo-videos` release](https://github.com/uyuutosa/tensor/releases/tag/demo-videos). The first four come in Japanese and English; the last three are in Japanese, with Japanese subtitles.

(video-checked-equations)=
## Equations checked on every save

A watcher compiles the document each time it is saved. The score and the softmax of attention pass; a third equation written with `V_{d}` instead of `V_{k}` is rejected at its line in the LyX file; with `V_{k}` all three compile. 1 min 40 s.

<video controls preload="none" width="100%" poster="demo-videos/lyx-checked-equations-en.jpg" src="demo-videos/lyx-checked-equations-en.mp4"></video>

<p>Japanese: <a href="demo-videos/lyx-checked-equations.mp4">lyx-checked-equations.mp4</a></p>

(video-run-iris)=
## A paper that runs: softmax regression on the Iris data

The data, the initial values, the iterations and the updates are written in the document. Saving it checks the indices, compiles, runs 500 iterations and prints the loss and the accuracy; changing the learning rate and saving computes again. 2 min.

<video controls preload="none" width="100%" poster="demo-videos/lyx-run-iris-en.jpg" src="demo-videos/lyx-run-iris-en.mp4"></video>

<p>Japanese: <a href="demo-videos/lyx-run-iris.mp4">lyx-run-iris.mp4</a></p>

(video-torus-field-lines)=
## Field lines of a torus

The algorithm is written as indented items: 14,400 steps outside, the 12 stages of DOP853 inside, with the magnetic field from segment Biot–Savart. 160 field lines run in 20 processes; the Poincaré sections and a three.js view update when the run ends. Raising the current of the ELM coils breaks the outer surfaces. 2 min 40 s.

<video controls preload="none" width="100%" poster="demo-videos/lyx-torus-field-lines-en-1280.jpg" src="demo-videos/lyx-torus-field-lines-en-1280.mp4"></video>

<p>Japanese: <a href="demo-videos/lyx-torus-field-lines-1280.mp4">lyx-torus-field-lines-1280.mp4</a></p>

(video-torus-devices)=
## The same paper with other coils

Not one equation changes; only the coil data does. A tokamak with poloidal-field coils gets a divertor X-point, and a heliac (32 circular coils whose centres wind four times around a ring conductor) gets a crescent-shaped section with chains of magnetic islands. 2 min 40 s.

<video controls preload="none" width="100%" poster="demo-videos/lyx-torus-devices-en-1280.jpg" src="demo-videos/lyx-torus-devices-en-1280.mp4"></video>

<p>Japanese: <a href="demo-videos/lyx-torus-devices-1280.mp4">lyx-torus-devices-1280.mp4</a></p>

(video-equilibrium)=
## A free-boundary equilibrium, its field lines, and a heliotron

The Grad–Shafranov equation is written as a sum of Green's functions with the complete elliptic integrals `K` and `E`; the coil currents are solved so that the boundary points lie on one flux surface. The field lines are then traced in that equilibrium, and the last part follows a heliotron (two helical coils, six turns a revolution). In Japanese. 4 min 55 s.

<video controls preload="none" width="100%" poster="demo-videos/lyx-equilibrium-heliotron-1280.jpg" src="demo-videos/lyx-equilibrium-heliotron-1280.mp4"></video>

(video-tensor-papers)=
## Christoffel symbols, the Ricci tensor and Boozer coordinates

Light around a rotating black hole from the metric through the Christoffel symbols and the geodesic equation; the Ricci tensor of the same metric, which vanishes in vacuum; and Boozer coordinates of a heliotron from the magnetic differential equation. In Japanese. 4 min 15 s.

<video controls preload="none" width="100%" poster="demo-videos/lyx-tensor-papers-1280.jpg" src="demo-videos/lyx-tensor-papers-1280.mp4"></video>

(video-stress-variational)=
## The stress tensor, and a 3-D equilibrium by minimising the energy

The covariant divergence of the stress tensor checks that pressure and magnetic force balance in the equilibrium; with the pressure wrongly scaled by 1.5 the force left over grows. The second paper finds the shape of the flux surfaces that minimises the energy, with the gradient written as equations and conjugate-gradient descent as the iteration: first an axisymmetric case with an exact solution, then a five-period stellarator, without and with pressure. Only the data changes between them. In Japanese. 3 min 20 s.

<video controls preload="none" width="100%" poster="demo-videos/lyx-stress-variational.jpg" src="demo-videos/lyx-stress-variational.mp4"></video>

## Credits

Japanese narration: VOICEVOX:No.7 (Announce), used non-commercially. English narration: Kokoro-82M ([hexgrad/Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M), Apache-2.0), voice `af_heart`.
