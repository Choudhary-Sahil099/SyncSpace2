# SyncSpace on Kubernetes

Local development deployment for Kubernetes (Docker Desktop or Minikube). Existing Docker Compose remains supported. This is not a production high-availability cluster.

## 1. Requirements

- Docker Desktop with Kubernetes enabled, or Minikube with a Docker driver.
- `kubectl` configured for the intended **local** cluster. Check `kubectl config current-context` before making changes.
- Recommended: at least 4 CPU cores, 8 GB RAM available to the cluster, and 17 GiB of provisionable persistent storage plus image space.
- A default StorageClass (`kubectl get storageclass`). Minikube and Docker Desktop normally provide local dynamic provisioning.

## 2. Build images

From the project root, in PowerShell:

```powershell
docker build -t syncspace-backend:k8s ./backend
docker build -t syncspace-frontend:k8s -f frontend/Dockerfile.k8s ./frontend
```

For Minikube, if it is not already running, start it with `minikube start --driver=docker --cpus=4 --memory=8192`. Then load the images into its image store:

```powershell
minikube image load syncspace-backend:k8s
minikube image load syncspace-frontend:k8s
```

Docker Desktop clusters using an image store separate from Docker may need image import or a reachable registry. Verify images are available to the selected cluster; if using a registry, tag/push images and change the image references in the app manifests (including init containers).

## 3. Create credentials and deploy

```powershell
powershell -File ./k8s/create-secrets.ps1
kubectl apply -k k8s
kubectl -n syncspace get pods,svc,pvc
kubectl -n syncspace rollout status deployment/api --timeout=300s
kubectl -n syncspace rollout status deployment/worker --timeout=300s
kubectl -n syncspace rollout status deployment/frontend --timeout=300s
```

The secret helper generates new random credentials only when no Secret exists. Keep the Secret for the lifetime of the local PostgreSQL data. Deleting or replacing it without rotating credentials in PostgreSQL will break authentication. Kubernetes Secrets are not encryption by themselves.

If deployment is slow, inspect events and logs instead of assuming a timeout means failure:

```powershell
kubectl -n syncspace get events --sort-by=.metadata.creationTimestamp
kubectl -n syncspace logs deployment/api
kubectl -n syncspace logs deployment/worker -c create-topic
kubectl -n syncspace logs deployment/worker -c worker
```

## 4. Open the application

```powershell
kubectl -n syncspace port-forward service/frontend 5173:8080
```

Keep this terminal open. Browse to http://localhost:5173. Test http://localhost:5173/api/health and http://localhost:5173/api/ready. For Swagger, use a separate terminal:

```powershell
kubectl -n syncspace port-forward service/api 8000:8000
```

Open http://localhost:8000/docs. For the MinIO console, optionally forward `service/minio 9001:9001` in another terminal. Keep the default loopback-only port-forward binding.

## Architecture

```mermaid
flowchart LR
  B[Browser] --> F[Frontend Service / Nginx]
  F -->|REST and WebSocket| S[API Service]
  S --> A1[FastAPI Pod 1]
  S --> A2[FastAPI Pod 2]
  A1 --> P[(PostgreSQL PVC)]
  A2 --> P
  A1 <--> R[(Redis PVC)]
  A2 <--> R
  P --> W[Single outbox worker]
  R --> W
  W --> K[(Kafka PVC)]
  W --> M[(MinIO PVC)]
```

| Workload | Replicas | Notes |
| --- | --- | --- |
| frontend | 1 | Static React build, Nginx proxies `/api/` and `/ws/` |
| api | 2 | Shared DB, Redis and JWT; Kubernetes Service balances new connections |
| worker | 1 | Recreate strategy avoids overlapping outbox publishers |
| postgres, redis, kafka, minio | 1 each | Recreate deployments with individual PVCs; no HA |

API readiness checks PostgreSQL and Redis; liveness is separate. API/worker schema creation is serialized using a PostgreSQL transaction advisory lock, avoiding concurrent `create_all` at boot. The worker's init containers wait for API/MinIO readiness and create the Kafka topic before startup. Kafka runs single-node KRaft with a persistent log directory.

## 5. Validate collaboration and persistence

- Register two users in separate browser profiles. Create and share a document with editor access. Edit from both profiles, refresh and compare text.
- Request a snapshot and check worker logs and snapshot history.
- With a document saved, restart the PostgreSQL pod (`kubectl -n syncspace rollout restart deployment/postgres`) and wait for readiness. Reopen the document. Brief downtime is expected.
- Inspect API replicas with `kubectl -n syncspace get pods -l app=api -o wide`. To prove cross-pod collaboration, connect clients via separate direct port-forwards to distinct API pods and run the WebSocket test; simply opening two browser tabs does not prove distinct pods were selected.
- For a repeatable smoke test, install `websockets` in a Python environment and run `python k8s/smoke-test.py` with the frontend port-forward active. This creates two disposable accounts and a test document; it deletes the document on success. Accounts remain.

## 6. Scaling and optional ingress

Manual scaling:

```powershell
kubectl -n syncspace scale deployment/api --replicas=3
kubectl -n syncspace get pods -l app=api
```

Alternatively, if a working Metrics Server is installed (`kubectl top pods -n syncspace`), enable the optional HPA:

```powershell
kubectl apply -f k8s/optional/api-hpa.yaml
kubectl -n syncspace get hpa
```

HPA targets 70% average CPU utilization, between 2 and 5 API replicas. CPU is only a starting point; WebSocket connection counts and latency are better complementary metrics. A new `kubectl apply -k k8s` reapplies the base replica count of 2; the HPA will reconcile it afterward. Remove HPA before manual scaling.

Optional ingress: `k8s/optional/ingress.yaml` routes `syncspace.local` to Nginx. A compatible ingress controller, correct ingressClassName if needed, local hostname resolution and controller address are prerequisites. Configure TLS and controller WebSocket idle timeouts before any non-local use. Port-forwarding works without an ingress controller.

Do not scale the worker beyond one without redesigning outbox row claiming, per-document ordering and snapshot coordination. Scaling API pods does not guarantee uninterrupted connections or eliminate database bottlenecks.

## 7. Stop / reset

Stop application compute while preserving PVCs and secrets:

```powershell
kubectl -n syncspace delete hpa api --ignore-not-found
kubectl -n syncspace scale deployment --all --replicas=0
```

Resume via `kubectl apply -k k8s`. To **permanently delete the development environment and its PVCs and secrets**, use `kubectl delete namespace syncspace` only after backing up any required data. The underlying PV retention policy determines whether storage itself is removed.

Docker Compose and Kubernetes use different volumes; existing Compose data is not migrated automatically. Production would require Alembic, backups and restore tests, HA/managed backing services, secure networking/TLS, secret management, monitoring and tested rolling upgrades.
