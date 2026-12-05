# Jour 54/60 — Empaqueter notre application Django avec Helm (dev et prod)
 
> Dépôt de l'application : [`ndongchrist/django-production-grade-app-aws`](https://github.com/ndongchrist/django-production-grade-app-aws)
> Dépôt de l'infrastructure : [`ndongchrist/django-production-grade-infrastructure-aws`](https://github.com/ndongchrist/django-production-grade-infrastructure-aws)
 
## 🎯 Objectif
 
Au jour 53, on a découvert Helm avec un chart public. Aujourd'hui, on écrit **notre propre chart**
pour l'application Django, et on l'utilise pour déployer **deux environnements** à partir du même code :
 
- **dev** : 1 pod, déployé automatiquement à chaque `git push` ;
- **prod** : 3 pods avec plus de ressources, déployé **après approbation**, et seulement si la dev a réussi.
 
⏱️ Durée : environ 2 h · 💰 Coût : celui du cluster EKS (≈ 0,25 à 0,35 $/heure) + 2 load balancers. Pense au nettoyage !
 
## 🔄 Avant / après
 
| Jour 52 (YAML brut) | Jour 54 (Helm) |
|---|---|
| `sed` remplace `IMAGE_PLACEHOLDER` dans les fichiers | `--set image.tag=...` : des paramètres propres |
| Un seul environnement | Dev et prod, avec **le même chart** et deux petits fichiers de valeurs |
| `kubectl apply` fichier par fichier | Une **release** Helm versionnée, avec historique |
| Une étape de rollback écrite à la main | `--rollback-on-failure` : Helm revient en arrière tout seul |
 
## 🧩 Ce qu'on construit
 
```
 git push sur main
       │
       ▼
 1. Tests Django + vérification du chart
       │
 2. Build de l'image → ECR (étiquette = SHA du commit)
       │
 3. helm upgrade --install → namespace django-dev   (1 pod)   automatique
       │  échec ? → rollback automatique, et la prod n'est jamais touchée
       ▼
    ⏸️  Approbation manuelle (environnement GitHub "production")
       │
 4. helm upgrade --install → namespace django-prod  (3 pods)
```
 
## ✅ Prérequis
 
- Le cluster EKS `devops60-eks` en marche, créé avec le dépôt
  [`django-production-grade-infrastructure-aws`](https://github.com/ndongchrist/django-production-grade-infrastructure-aws) :
```bash
cd infra && terraform apply
aws eks update-kubeconfig --name devops60-eks --region eu-west-3
```
- Le rôle IAM `github-actions-deploy` et la variable GitHub `AWS_DEPLOY_ROLE_ARN` du jour 52
- Helm installé en local (jour 53) : `helm version`
 
> ⚠️ **Avant de commencer** : si tu as fait la démo du rollback au jour 52, vérifie que le `Dockerfile`
> écoute bien sur le port **8000** (et pas 8080), sinon tous les déploiements échoueront.
 
## 📁 Structure du dépôt
 
```
django-production-grade-app-aws/
├── app/                          # l'application Django (inchangée, sauf l'affichage de l'environnement)
├── chart/
│   └── django-app/               # 🆕 notre chart Helm
│       ├── Chart.yaml            # la carte d'identité du chart
│       ├── values.yaml           # les valeurs par défaut
│       ├── values-dev.yaml       # ce qui change en dev
│       ├── values-prod.yaml      # ce qui change en prod
│       └── templates/
│           ├── _helpers.tpl      # morceaux réutilisables
│           ├── deployment.yaml
│           ├── service.yaml
│           └── NOTES.txt         # message affiché après chaque déploiement
├── iam-deploy-policy.json
├── iam-trust-policy.json         # 🆕 politique de confiance mise à jour
├── docs/jour-52.md
└── .github/workflows/ci-cd.yml   # pipeline mis à jour
```
 
Le dossier `k8s/` du jour 52 disparaît : il est remplacé par le chart.
 
---
 
## Étape 1 — `Chart.yaml` : la carte d'identité
 
```yaml
apiVersion: v2
name: django-app
version: 0.1.0        # version du CHART
appVersion: "1.0.0"   # version de l'APPLICATION par défaut
```
 
Rappel du jour 53 : `version` change quand on modifie **le chart** ; `appVersion` décrit **l'application**.
Dans notre cas, le pipeline donne toujours l'étiquette exacte de l'image (le SHA du commit),
donc `appVersion` ne sert que de valeur de secours.
 
> 💡 **Pourquoi ne pas utiliser `helm create` ?** Le chart généré contient beaucoup de fichiers
> (Ingress, HPA, ServiceAccount, tests…) dont on n'a pas besoin. On l'écrit à la main
> pour **comprendre chaque ligne**. C'est aussi ce qu'on fait en entreprise : un chart contient
> uniquement ce dont l'application a besoin.
 
## Étape 2 — Les valeurs : un fichier par défaut, deux fichiers de différences
 
### `values.yaml` : tout ce qui est réglable
 
Chaque réglage du jour 52 qui était écrit « en dur » devient une valeur :
nombre de pods, image, port, type de Service, variables d'environnement, probes, ressources, stratégie de mise à jour.
 
```yaml
replicaCount: 1
image:
  repository: ""   # fourni par le pipeline
  tag: ""          # fourni par le pipeline (SHA du commit)
environment: dev
containerPort: 8000
service:
  type: ClusterIP
  port: 80
# ...
```
 
### `values-dev.yaml` et `values-prod.yaml` : seulement les différences
 
| Réglage | Dev | Prod |
|---|---|---|
| `replicaCount` | 1 | 3 |
| `environment` | dev | prod |
| `service.type` | LoadBalancer | LoadBalancer |
| CPU / mémoire | petites (par défaut) | plus élevées |
 
> 🧠 **La bonne pratique** : les fichiers d'environnement ne répètent **pas** les valeurs par défaut.
> Ils contiennent uniquement ce qui change. En lisant `values-prod.yaml`, on voit immédiatement
> ce qui distingue la prod de la dev.
 
Helm fusionne les fichiers dans cet ordre : `values.yaml`, puis le fichier donné avec `-f`,
puis les `--set`. **Le dernier gagne.**
 
## Étape 3 — `_helpers.tpl` : ne jamais se répéter
 
Ce fichier définit des morceaux réutilisables, appelés avec `include` :
 
| Helper | Rôle |
|---|---|
| `django-app.fullname` | Le nom des ressources : celui de la release |
| `django-app.tag` | Le tag de l'image, ou `appVersion` à défaut |
| `django-app.image` | L'image complète `dépôt:tag`. Grâce à `required`, **Helm refuse de déployer** si le dépôt n'est pas fourni |
| `django-app.selectorLabels` | Les labels qui servent à **retrouver** les pods |
| `django-app.labels` | Les labels standards posés sur toutes les ressources |
 
### Deux familles de labels, et pourquoi c'est important
 
- Les **selector labels** (`app.kubernetes.io/name` et `instance`) relient le Deployment et le Service aux pods.
  Ils ne doivent **jamais changer** : Kubernetes refuse de modifier le sélecteur d'un Deployment existant.
- Les **labels standards** ajoutent des informations utiles (version, environnement, chart, `managed-by: Helm`).
  Ils peuvent changer à chaque déploiement.
 
C'est pour ça qu'on ne met surtout pas la version dans le sélecteur.
 
Essaie :
```bash
kubectl get pods -A -l app.kubernetes.io/managed-by=Helm
kubectl get pods -A -l environment=prod
```
 
## Étape 4 — Les templates
 
### `templates/deployment.yaml`
 
Compare-le au `deployment.yaml` du jour 52 : la structure est **identique**,
seules les valeurs écrites en dur sont remplacées par des expressions :
 
| Jour 52 | Jour 54 |
|---|---|
| `replicas: 1` | `replicas: {{ .Values.replicaCount }}` |
| `image: IMAGE_PLACEHOLDER` | `image: {{ include "django-app.image" . \| quote }}` |
| `value: VERSION_PLACEHOLDER` | `value: {{ include "django-app.tag" . \| trunc 7 \| quote }}` |
| Les probes recopiées | `{{- toYaml .Values.probes.readiness \| nindent 12 }}` |
| Les ressources recopiées | `{{- toYaml .Values.resources \| nindent 12 }}` |
 
Deux nouveautés :
 
- **Une boucle `range`** transforme le dictionnaire `env` de `values.yaml` en variables d'environnement.
  Pour ajouter une variable à Django, il suffit d'ajouter une ligne dans un fichier de valeurs.
- **`APP_ENV`** transmet l'environnement à Django, qui l'affiche sur la page (jaune en dev, vert en prod).
 
### `templates/service.yaml`
 
Le type (`ClusterIP` ou `LoadBalancer`) et le port deviennent des valeurs.
`targetPort: http` vise le port **nommé** `http` du conteneur : si on change `containerPort`, le Service suit tout seul.
 
### `templates/NOTES.txt`
 
Le message affiché après chaque `helm install` ou `helm upgrade` : environnement, révision, image,
et la commande pour obtenir l'adresse. Il s'adapte au type de Service grâce à un `if`.
 
## Étape 5 — Tester le chart en local, sans cluster
 
Toujours vérifier le YAML produit **avant** de l'envoyer au cluster :
 
```bash
helm lint chart/django-app -f chart/django-app/values-dev.yaml --set image.repository=test/django-app
 
helm template django-app chart/django-app \
  -f chart/django-app/values-prod.yaml \
  --set image.repository=test/django-app \
  --set image.tag=abc1234
```
 
Compare la dev et la prod d'un coup d'œil :
 
```bash
diff \
  <(helm template django-app chart/django-app -f chart/django-app/values-dev.yaml  --set image.repository=x) \
  <(helm template django-app chart/django-app -f chart/django-app/values-prod.yaml --set image.repository=x)
```
 
Et vérifie le garde-fou `required` :
 
```bash
helm template django-app chart/django-app
# Error: ... image.repository est obligatoire (--set image.repository=...)
```
 
## Étape 6 — Préparer le cluster
 
Supprime l'ancien déploiement du jour 52 (et son load balancer), puis crée les deux nouveaux namespaces :
 
```bash
kubectl delete namespace django --ignore-not-found
kubectl create namespace django-dev
kubectl create namespace django-prod
```
 
> 💡 Comme au jour 52, on crée les namespaces **à la main** : le pipeline n'a des droits
> **que dans** ces namespaces, il ne peut pas en créer.
 
## Étape 7 — Mettre à jour les accès AWS (console)
 
### 7.1 L'accès au cluster (access entry)
 
L'access entry du jour 52 autorisait le namespace `django`. On la met à jour :
 
1. **EKS** → **Clusters** → `devops60-eks` → onglet **Access**
2. Clique sur l'access entry du rôle `github-actions-deploy`
3. Dans **Access policies**, sélectionne `AmazonEKSEditPolicy` → **Edit**
   (ou supprime-la puis **Add access policy**)
4. **Access scope** : **Kubernetes namespace** → saisis `django-dev` **et** `django-prod`
5. Enregistre
 
> 💡 `AmazonEKSEditPolicy` autorise aussi la gestion des **Secrets** du namespace.
> C'est indispensable : Helm y range l'historique de chaque release (vu au jour 53).
 
### 7.2 La politique de confiance du rôle
 
⚠️ **Le piège du jour 51 revient !** Le job de prod utilise `environment: production`.
Dans ce cas, le `sub` du jeton GitHub ne contient plus la branche, mais l'environnement :
 
```
repo:ndongchrist/django-production-grade-app-aws:environment:production
```
 
Sans mise à jour, le déploiement en prod échouera avec `Not authorized to perform sts:AssumeRoleWithWebIdentity`.
 
1. **IAM** → **Roles** → `github-actions-deploy` → onglet **Trust relationships** → **Edit trust policy**
2. Colle le contenu de `iam-trust-policy.json`, en remplaçant `ACCOUNT_ID` par ton numéro de compte
3. **Update policy**
 
Les deux lignes autorisées sont maintenant :
- `...:ref:refs/heads/main` → les jobs de tests, build et dev
- `...:environment:production` → le job de prod
 
## Étape 8 — Créer l'environnement GitHub `production`
 
1. Dans le dépôt : **Settings** → **Environments** → **New environment** → `production`
2. Coche **Required reviewers** et ajoute-toi
3. **Save protection rules**
 
À chaque déploiement en prod, GitHub attendra ton feu vert.
 
## Étape 9 — Le pipeline expliqué
 
Quatre jobs qui s'enchaînent :
 
| Job | Quand | Ce qu'il fait |
|---|---|---|
| **1. Tests** | Toujours (push et pull request) | Tests Django + `helm lint` et `helm template` pour la dev **et** la prod |
| **2. Build** | Push sur `main` | Image Docker étiquetée avec le SHA, poussée dans ECR |
| **3. DEV** | Après le build | `helm upgrade --install` dans `django-dev`, automatiquement |
| **4. PROD** | Après la dev, **et** après ton approbation | `helm upgrade --install` dans `django-prod` |
 
### La commande de déploiement
 
```bash
helm upgrade --install django-app chart/django-app \
  --namespace django-dev \
  -f chart/django-app/values-dev.yaml \
  --set image.repository="$REPOSITORY" \
  --set image.tag="$GITHUB_SHA" \
  --wait --rollback-on-failure --timeout 3m
```
 
| Option | Rôle |
|---|---|
| `upgrade --install` | Installe la première fois, met à jour ensuite |
| `-f values-dev.yaml` | Les réglages de l'environnement |
| `--set image...` | L'image exacte construite par ce pipeline |
| `--wait` | Attend que les pods soient **vraiment prêts** (les probes passent) |
| `--rollback-on-failure` | Si ce n'est pas le cas avant le `--timeout`, **retour automatique** à la version précédente |
 
> 💡 `--rollback-on-failure` remplace l'étape de rollback qu'on avait écrite à la main au jour 52.
> Avec Helm 3, l'option équivalente s'appelle `--atomic`.
 
### Pourquoi la prod attend la dev
 
`needs: deploy-dev` : si le déploiement en dev échoue, **le job de prod ne démarre jamais**.
La dev sert de répétition générale : une erreur y est détectée **avant** d'atteindre les utilisateurs.
 
---
 
## 🚀 Démo 1 — Deux environnements, un seul chart
 
```bash
git rm -r k8s
git add .
git commit -m "Jour 54 : chart Helm, environnements dev et prod"
git push
```
 
Dans l'onglet **Actions** : tests → build → dev… puis le pipeline **s'arrête et attend**.
Clique sur **Review deployments** → coche `production` → **Approve and deploy**.
 
Compare les deux environnements :
 
```bash
helm list -A
kubectl get pods -n django-dev    # 1 pod
kubectl get pods -n django-prod   # 3 pods
kubectl get svc -A | grep django-app
```
 
Ouvre les deux adresses : la page affiche **DEV** en jaune et **PROD** en vert, avec la même version.
Rafraîchis la prod plusieurs fois : le nom du pod change entre les trois copies.
 
## 📜 Démo 2 — L'historique des releases
 
Fais une petite modification dans `app/core/views.py`, pousse, approuve la prod, puis :
 
```bash
helm history django-app -n django-prod
helm get values django-app -n django-prod
kubectl get secrets -n django-prod | grep sh.helm.release
```
 
Chaque déploiement est une **révision**, avec son image et ses valeurs exactes.
 
## 🚨 Démo 3 — La dev protège la prod
 
On introduit une erreur de **configuration**, qu'aucun test Python ne peut voir.
Dans `chart/django-app/values-dev.yaml`, ajoute :
 
```yaml
probes:
  path: /sante/
```
 
Cette URL n'existe pas : les nouveaux pods ne seront jamais « prêts ».
 
```bash
git commit -am "Bug : mauvaise URL de santé en dev"
git push
```
 
Que se passe-t-il ?
1. ✅ Tests et vérification du chart : OK (le YAML est valide)
2. ✅ Build : OK
3. ❌ Dev : les nouveaux pods ne passent jamais la readiness probe → après 3 minutes, **Helm revient tout seul** à la révision précédente
4. ⛔ Prod : le job **ne démarre même pas**
 
```bash
helm history django-app -n django-dev
```
 
Tu vois la révision en échec, suivie d'une révision « Rollback to … ». Pendant tout ce temps,
l'ancienne version de la dev est restée en ligne (`maxUnavailable: 0`), et **la prod n'a jamais été touchée**.
 
Retire les lignes ajoutées et pousse pour corriger.
 
## ⏪ Démo 4 — Rollback manuel
 
Imagine qu'une version déployée en prod fonctionne techniquement, mais contient un bug métier.
On revient à la révision précédente en une commande :
 
```bash
helm history django-app -n django-prod
helm rollback django-app -n django-prod     # révision précédente
helm history django-app -n django-prod
```
 
> ⚠️ C'est une solution d'urgence. Le prochain `git push` redéploiera le code de `main` :
> il faut aussi corriger le code (ou annuler le commit avec `git revert`).
 
---
 
## 🛠️ Erreurs fréquentes
 
| Erreur | Cause | Solution |
|---|---|---|
| `image.repository est obligatoire` | `--set image.repository` absent | Le pipeline le fournit ; en local, ajoute `--set image.repository=...` |
| `Not authorized to perform sts:AssumeRoleWithWebIdentity` (job PROD uniquement) | Le `sub` `environment:production` n'est pas dans la politique de confiance | Étape 7.2 |
| `secrets is forbidden` / `cannot list resource "secrets"` | L'access entry ne couvre pas le namespace | Étape 7.1 : `django-dev` **et** `django-prod` |
| `namespaces "django-dev" not found` | Namespace pas créé | Étape 6 |
| `UPGRADE FAILED: ... context deadline exceeded` | Les pods ne deviennent pas prêts avant le timeout | `kubectl describe pod -n <ns> <pod>` et `kubectl logs -n <ns> <pod>` |
| `has no deployed releases` | La toute première installation a échoué | `helm uninstall django-app -n <ns>`, corrige, puis relance |
| `another operation (install/upgrade/rollback) is in progress` | Un déploiement précédent a été interrompu | `helm history`, puis `helm rollback` vers la dernière révision « deployed » |
| `field is immutable` sur `spec.selector` | Les selector labels ont changé | Ne jamais modifier `django-app.selectorLabels` ; sinon, désinstaller puis réinstaller |
| Pods `Pending` en prod | Pas assez de place sur les nœuds | `kubectl describe pod` ; réduis les `requests` ou `replicaCount` |
 
## 📝 Exercices
 
1. **Un environnement de plus** : crée `values-staging.yaml` (2 pods) et déploie-le à la main dans un namespace `django-staging`.
2. **Une nouvelle variable** : ajoute `APP_MESSAGE` dans `env` de `values-prod.yaml` uniquement, affiche-la dans la page Django, et vérifie qu'elle n'apparaît qu'en prod.
3. **Version du chart** : modifie un template, augmente `version` dans `Chart.yaml`, et retrouve la nouvelle version dans `helm list -A` (colonne `CHART`).
4. **Le garde-fou** : rends `replicaCount` obligatoire avec `required`, puis vérifie le message d'erreur avec `helm template`.
5. **Lecture** : quelle est la valeur finale de `resources.limits.cpu` en dev ? Et en prod ? Explique l'ordre de fusion des valeurs.
 
## 🧹 Nettoyage — dans cet ordre !
 
Les load balancers sont créés par **Kubernetes** : supprime-les avant de détruire l'infrastructure.
 
```bash
helm uninstall django-app -n django-dev
helm uninstall django-app -n django-prod
kubectl delete namespace django-dev django-prod
# attends 1 à 2 minutes que les load balancers disparaissent
cd infra && terraform destroy   # dans le dépôt django-production-grade-infrastructure-aws
```
 
Quand tu recrées le cluster, pense à recréer les namespaces (étape 6) et l'access entry (étape 7.1).
 
## 🔜 Prochaine étape
 
Aujourd'hui, c'est le **pipeline** qui pousse les changements vers le cluster.
Demain, on inverse la logique avec **ArgoCD** et le **GitOps** : c'est le cluster qui va lire Git
et se synchroniser tout seul. Notre chart Helm sera directement utilisé par ArgoCD.
 