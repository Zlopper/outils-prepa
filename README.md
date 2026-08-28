# prepa — outil personnel d'assistance MPSI

Un CLI qui sert à trois choses : noter ses erreurs, se souvenir de ce que
demandent les colleurs, et retrouver un document. Rien d'autre.

**La règle qui gouverne tout l'outil : une interaction doit coûter moins de
60 secondes.** Toute commande de saisie tient sur une ligne, sans question
interactive, sans confirmation.

---

## Installation (Debian Crostini)

**Python 3.12 minimum.** Le moteur de migrations utilise `Connection.autocommit`
et `sqlite3.LEGACY_TRANSACTION_CONTROL`, apparus en 3.12 : sans eux,
l'annulation d'une migration ratée ne serait qu'un vœu. La machine est en
3.13.5.

Debian applique la PEP 668 : `pip install` hors environnement virtuel est
refusé par le système. Un venv est donc obligatoire.

```bash
cd ~/outils-prepa
python3 -m venv .venv
.venv/bin/pip install -e ".[index,dev]"   # [index] = extraction du texte des PDF
.venv/bin/prepa init
```

Pour appeler `prepa` sans préfixer par `.venv/bin`, ajouter dans `~/.bashrc` :

```bash
export PATH="$HOME/outils-prepa/.venv/bin:$PATH"
```

Vérification :

```bash
prepa --help          # doit s'afficher en moins de 300 ms
.venv/bin/pytest -q
```

---

## Les six commandes du quotidien

Avec, pour chacune, l'alias qui la ramène à deux ou trois lettres. À coller
dans `~/.bashrc` :

```bash
alias pc='prepa carnet add'      # noter une erreur
alias ps='prepa carnet stats'    # où est-ce que je saigne
alias pk='prepa colles add'      # noter une colle
alias pt='prepa colles themes'   # ce qui revient chez un colleur
alias pf='prepa index find'      # retrouver un document
alias pl='prepa chap ls'         # la liste des chapitres
```


## L'interface graphique

```bash
prepa web installer      # une seule fois : pose l'icone dans le lanceur ChromeOS
```

Ensuite, **un clic sur l'icone suffit** : elle demarre le serveur s'il ne
tourne pas, attend qu'il reponde, et ouvre la fenetre. Aucune commande a taper,
jamais. C'est le seul critere qui comptait pour cette partie.

```bash
prepa web etat           # depannage : le serveur tourne-t-il, et ou
prepa web arreter
```

L'application couvre les huit modules. Dans l'ordre des onglets : **noter une
erreur** (le formulaire est la premiere chose visible, c'est le geste le plus
frequent), **les statistiques du carnet**, **les colles** avec ce que repete
chaque colleur, **l'entrainement au calcul** chronometre, **les cartes Anki**,
**le digest d'anglais**, **les citations**, **les documents**, et **le cout**
des appels au modele.

**Les appels au modele durent une dizaine de secondes, et la page ne se fige
jamais.** Le serveur rend un identifiant de tache en une milliseconde, travaille
derriere, et l'interface affiche le temps ecoule pendant que les autres onglets
continuent de repondre en quelques millisecondes.

**Avant chaque appel, un devis.** L'interface chiffre en centimes ce que
l'envoi coutera — sans rien envoyer — et attend un clic. Au-dela de dix
centimes, elle le dit explicitement. Il n'y a pas de `--oui` invisible cote
web : la confirmation se donne dans la page.

**Et la relecture des cartes ne se contourne pas.** L'onglet Cartes affiche les
brouillons un par un, editables, avec deux boutons. L'export ne prend aucune
carte en parametre : il va chercher lui-meme celles qui sont validees. Un test
tente l'export d'un brouillon *par une requete HTTP* et verifie le refus.

**Comment ca tient.** Le serveur est en bibliotheque standard — `http.server`,
rien d'autre — et ecoute sur le port 8317 de toutes les interfaces du
conteneur, parce que ChromeOS le joint par `penguin.linux.test` et que
`127.0.0.1` seul le rendrait injoignable. **Un jeton aleatoire est donc tire a
chaque demarrage** et ecrit en `600` : toute requete sans jeton valide recoit
un 403, la page comprise. Le lanceur le met dans l'URL, la page le range et
l'efface de la barre d'adresse.

La page est un seul fichier HTML, du CSS et du JavaScript ecrit a la main :
24 Ko au total, **aucune requete vers l'exterieur, aucune etape de
compilation**. Corriger un detail, c'est editer un fichier et rafraichir.

Le CLI n'a pas bouge et reste le filet quand l'interface a un probleme :
`tests/test_reference.py` fige la sortie de 28 commandes et echoue si elle
change.


### 1. Noter une erreur — `prepa carnet add`

```bash
pc m7 calc "signe oublié en intégrant par parties" -p 2 -c DS
```

`m7` = chapitre 7 de maths. Le type accepte n'importe quel préfixe non ambigu
(`calc`, `red`, `meth`, `cours`, `etou`), le contexte aussi (`ds`, `dm`, `col`,
`td`, `tp`). La date vaut aujourd'hui, le contexte vaut `autre`, les points
valent 0 : on ne tape que ce qui n'est pas devinable. `-` à la place du
chapitre pour une erreur qui n'en concerne aucun.

Faute de frappe ? La ligne se supprime par son id, celui de la première
colonne de `carnet ls` :

```bash
prepa carnet rm 42          # affiche la ligne et demande confirmation
prepa carnet rm 42 --force  # supprime sans rien demander
```

Il n'y a pas de commande d'édition : retaper la ligne coûte moins cher que
d'apprendre une syntaxe de modification. `prepa colles rm <id>` fonctionne de
la même façon.

### 2. Voir où ça saigne — `prepa carnet stats`

```bash
ps --depuis 60j              # croisement chapitre × type d'erreur
ps --par type                # ou : chapitre, matiere, contexte
```

Une ligne par chapitre, une colonne par type d'erreur, le total de points
perdus, trié du plus coûteux au moins coûteux.

### 3. Noter une colle — `prepa colles add`

```bash
pk Dupont m7 "suites adjacentes" -n 14 --bloc "récurrence bancale"
```

**Forme recommandée :** le second argument est un chapitre (`m7`), et la
matière en est déduite — rien n'est saisi deux fois. Ce même argument accepte
aussi une matière seule, pour une colle qu'on ne rattache à aucun chapitre :

```bash
pk Dupont maths "suites adjacentes" --chap m7   # forme longue, équivalente
pk Martin physique "lentilles minces"           # sans chapitre
```

Une matière est reconnue comme telle en priorité : si un chapitre s'appelle
« Outils maths », `pk Dupont maths "..."` reste une colle de maths sans
chapitre, jamais un rattachement silencieux. Et si le positionnel et `--chap`
désignent deux chapitres différents, la commande s'arrête au lieu de choisir.

### 4. Anticiper le colleur — `prepa colles themes`

```bash
pt --colleur Dupont
```

Ce qui est déjà tombé chez lui, par fréquence décroissante, avec la date du
dernier passage et la moyenne des notes.

### 5. Retrouver un document — `prepa index find`

```bash
prepa index scan ~/Documents/prepa      # une fois de temps en temps
pf "intégration par parties" --matiere maths --type DS
```

Le scan est incrémental : les fichiers dont ni la taille ni la date n'ont
changé ne sont pas relus.

### 6. Voir les chapitres — `prepa chap ls`

```bash
pl maths
prepa chap import programme.txt         # 40 chapitres d'un coup
```

Le fichier d'import contient une ligne par chapitre, `matiere;numero;titre` ;
les lignes vides et celles commençant par `#` sont ignorées. L'import est
rejouable : un chapitre déjà présent est mis à jour, pas dupliqué.

```
maths;1;Logique et raisonnement
maths;2;Nombres complexes
physique;1;Optique géométrique
```

### 7. S'entrainer au calcul — `prepa calcul entrainer`

```bash
pe                                  # 10 questions, familles tirees au poids
pe -n 20 --famille derivation       # se concentrer sur une famille
pe --template dl_ordre_3            # ou sur un seul type de question
pe --seed 42                        # rejouer exactement la meme serie
```

Une question, une ligne, chronometree. `?` passe la question et montre la
reponse, `q` arrete la serie. Tout est enregistre : ce qui a ete demande, ce
qui a ete repondu, et en combien de temps.

```
[3/10] derivee d'une composee
  derivee de   sin(5*x + 3)
  = 5cos(5x+3)
  juste   7.4 s
```

**La correction est faite par sympy, jamais par comparaison de chaînes.**
`5cos(5x+3)`, `5*cos(5*x + 3)` et `cos(5*x+3)*5` sont la même réponse. La
multiplication implicite est acceptée, `ln` et `log` aussi, `e**x` comme
`exp(x)`. Une saisie vide ou incompréhensible compte comme une question passée,
jamais comme une erreur de l'outil.

**Ce qui revient le plus souvent.** Le poids d'une famille est une formule
fermée, sans modèle caché :

```
poids = 1
      + 3 x taux d'erreur sur 30 jours     (une question passée compte comme une erreur)
      + 2 x max(0, médiane de la famille / médiane globale - 1)
      + 1 si la famille n'a pas été tirée depuis 14 jours
```

Autrement dit : ce qu'on rate revient, ce qui prend anormalement longtemps
revient, et ce qu'on n'a pas vu depuis deux semaines revient. Rien ne
disparaît jamais complètement du tirage. La formule est lisible en clair :

```bash
prepa calcul familles            # le poids de chaque famille, et ce qui le compose
prepa calcul familles --detail   # les 15 templates, famille par famille
```

### 8. Fabriquer des cartes Anki — `prepa anki`

```bash
prepa anki proposer cours-suites.md --chap m7   # le LLM decoupe, en brouillon
prepa anki valider                              # tu relis, une carte a la fois
prepa anki export --deck "MPSI::Maths" -o maths.apkg
prepa anki ls --statut brouillon
```

Une carte passe par trois etats et **rien ne saute d'etape** : `brouillon` a la
sortie du LLM, `validee` seulement quand tu l'as relue, `exportee` une fois
dans le paquet. Une carte rejetee reste en base, elle n'est pas reproposee.

**Aucune option n'exporte un brouillon.** Ce n'est pas une regle de prudence,
c'est la forme du code : `exporter` ne prend aucune carte en parametre, elle va
chercher elle-meme celles qui sont validees. Une carte fausse generee
automatiquement puis apprise par coeur coute bien plus cher que l'appel qui l'a
produite, et l'erreur ne se voit qu'au concours.

La boucle de validation est reprenable : chaque decision est ecrite tout de
suite, `q` arrete, et relancer reprend sur les brouillons restants.

```
#12  theoreme_hypotheses  m7
  recto : Hypotheses du theoreme de la limite monotone ?
  verso : Suite croissante ET majoree. La croissance seule ne suffit pas.
  [v]alider [r]ejeter [e]diter [p]asser [q]uitter >
```

Le `guid` de chaque carte est tire une fois et ne bouge plus : re-exporter le
meme deck **met a jour** les cartes dans Anki au lieu de les dupliquer.

### La cle d'API

`prepa anki proposer` est la seule commande qui sorte sur le reseau. Elle lit
la cle dans la variable d'environnement, et nulle part ailleurs :

```bash
export ANTHROPIC_API_KEY=sk-ant-...
```

**Elle n'est volontairement pas lue depuis `config.toml`** : un fichier de
configuration finit copie, partage, ou pousse dans un depot. Une cle qui n'est
jamais ecrite sur le disque du projet ne peut pas fuir par la.

Le modele utilise est `claude-sonnet-5`, declare une fois dans `prepa/llm.py`.
Sur une annee de cours l'ecart avec un modele plus cher se chiffre en euros, et
chaque carte est de toute facon relue a la main. Changer cette constante suffit
a changer de modele — et invalide le cache, ce qui est voulu : deux modeles ne
decoupent pas un cours de la meme facon.

Les reponses sont mises en cache sous `~/.cache/prepa/llm/`. La cle de cache
hache le contenu envoye, **le texte du prompt** et l'identifiant du modele :
corriger un prompt invalide donc le cache, au lieu de resservir silencieusement
les cartes produites par l'ancienne version. Avant chaque envoi, la commande
annonce ce qu'elle s'apprete a transmettre ; au-dela de 20 000 caracteres elle
exige un `--oui` explicite. `prepa.llm` journalise chaque appel dans
`llm_appels` — un journal de cout, que rien ne relit.

### 9. Le digest d'anglais — `prepa anglais digest`

```bash
prepa anglais digest                # la semaine courante, 3 articles
prepa anglais digest -o ~/fiches    # ou ecrire la fiche
prepa anglais vocab                 # le vocabulaire deja rencontre
prepa anglais ls                    # les digests produits
```

Les flux sont dans `config.toml`, jamais en dur :

```toml
[anglais]
flux = [
    "https://feeds.bbci.co.uk/news/world/rss.xml",
    "https://www.theguardian.com/world/rss",
]
```

La commande prend trois articles inedits, **en alternant les sources** pour
qu'un flux prolixe ne fournisse pas la semaine entiere. Elle en extrait le
vocabulaire non trivial et les faits chiffres, ecrit une fiche markdown, et
cree une carte par mot nouveau.

**Un mot deja vu n'est jamais represente.** C'est le seul interet d'un digest
hebdomadaire : ne pas rabacher. L'unicite porte sur une forme normalisee, donc
« Sluggish » et « sluggish » sont le meme mot.

**Les cartes naissent en brouillon**, comme celles du module `anki`, et passent
par le meme `prepa anki valider` puis le meme `prepa anki export`. Il n'y a
qu'un seul chemin d'export dans tout l'outil, et un seul verrou.

Une limite a connaitre : **un flux RSS ne livre qu'un resume, pas l'article**.
Selon la source, c'est 100 ou 700 caracteres. En dessous de 300 l'entree est
ecartee — trois phrases ne contiennent pas de vocabulaire a apprendre, et
l'appel serait paye pour rien.

### 10. Les citations — `prepa cit`

```bash
prepa cit add "L'homme est condamné à être libre." \
    --oeuvre "L'Être et le Néant" --auteur Sartre --page 641 \
    --notion liberté --contre "Une liberté sans situation est une abstraction."
prepa cit find liberte          # « liberte » trouve « liberté »
prepa cit notions               # les notions couvertes, et celles sans contre-argument
prepa cit export -o citations.apkg
```

**Saisie exclusivement manuelle, aucun appel au modele.** C'est la lecture de
l'utilisateur, pas celle d'une machine : une citation approximative placee dans
une dissertation est une faute que le correcteur voit et que l'etudiant ne peut
pas defendre. Un test verifie que le module n'importe jamais `llm`.

Le `--contre` n'est pas decoratif. Une citation qu'on ne sait pas retourner ne
sert qu'a etre recitee, et `prepa cit notions` montre justement lesquelles n'en
ont pas encore.

Le recto de la carte part de la reference et le verso donne la citation : en
dissertation on part d'une idee et on cherche quoi citer, pas l'inverse.

Ces cartes-la naissent **validees** : leur texte a ete tape a la main, donc la
relecture a eu lieu au moment de la saisie. C'est la difference de fond avec
les cartes du modele, que personne n'a encore lues.

### 11. Ce que ca coute — `prepa cout`

```bash
prepa cout
```

```
operation         modele           appels  reseau  cache  tok_in  tok_out  centimes
analyser_article  claude-sonnet-5  3       3       0      3331    6064     6.7

total : 3 appels dont 0 servis par le cache  |  3331 + 6064 tokens  |  6.7 centimes
```

Un etat, pas un suivi : aucun historique, aucune tendance, aucun objectif. Les
anti-objectifs du projet valent aussi pour l'argent.

Avant chaque envoi, la commande annonce son cout estime. Au-dela de **10
centimes** elle exige un `--oui` explicite. Le seuil est exprime en argent et
non en caracteres, parce que « 20 000 caracteres » ne veut rien dire pour
personne. L'estimation est calibree sur des appels reels, a moins de 5 % pres :
un chapitre de cours long passe sans friction, un fichier envoye par erreur
s'arrete net.

### Référence de chapitre

Partout où un chapitre est attendu : `m7`. La lettre est l'initiale de la
matière — `m` maths, `p` physique, `c` chimie, `s` si, `i` info, `f` francais,
`a` anglais. Sont aussi acceptés l'identifiant numérique et une recherche sur
le titre, insensible à la casse et aux accents (`prepa carnet ls --chap
"suites adjacentes"`). Si la recherche désigne plusieurs chapitres, l'outil
liste les candidats et s'arrête : il ne choisit jamais à votre place.

---

## Comment nommer mes fichiers

```
<matiere>_<type>_<NN>[_ch<NN>][_<slug>].<ext>

matiere : maths | phys | chim | si | info | fr | ang
type    : DS | DM | TD | TP | colle | cours | corrige
NN      : numéro sur 2 chiffres
ch<NN>  : chapitre concerné, facultatif
slug    : texte libre en minuscules, tirets
```

```
maths_DS_03_ch07_suites-adjacentes.pdf
maths_corrige_03.pdf          → rattaché au DS 03 par (matiere, numero)
phys_cours_12_ch12.md
```

Un fichier hors convention est **indexé quand même**, avec matière, type et
numéro vides : la convention accélère la recherche, elle n'est pas une
condition d'entrée. Pour faire le ménage :

```bash
prepa index verifier ~/Documents/prepa    # liste les écarts et propose un nom
prepa index reconstruire                  # refait l'index plein texte s'il a dérivé
```

Le contenu est extrait des `.md`, `.txt`, `.tex` et `.pdf`, dans la limite de
200 Ko par document. Sont ignorés : les fichiers cachés, `.git`,
`node_modules`, et tout fichier de plus de 50 Mo.

---

## La base de données

```
~/.local/share/prepa/prepa.db      # toutes les données
~/.config/prepa/config.toml        # configuration (optionnelle, phases 2 et 3)
```

La variable `PREPA_DB` remplace le chemin de la base — pratique pour essayer
quelque chose sans risque :

```bash
PREPA_DB=/tmp/essai.db prepa init
```

**Sauvegarde.** Un `cp` du fichier suffit, à condition qu'aucune commande ne
soit en cours d'écriture (les commandes durent quelques millisecondes, donc en
pratique : toujours).

```bash
cp ~/.local/share/prepa/prepa.db ~/sauvegardes/prepa-$(date +%F).db
```

La base est en mode WAL : deux fichiers annexes `prepa.db-wal` et
`prepa.db-shm` peuvent exister à côté. Pour une copie parfaitement propre,
préférer :

```bash
sqlite3 ~/.local/share/prepa/prepa.db ".backup ~/sauvegardes/prepa.db"
```

Les migrations sont appliquées automatiquement et silencieusement par
n'importe quelle commande ; `prepa init` ne fait que ça, explicitement.

---

## Dépendances

| Paquet | Rôle | Pourquoi celle-là |
|---|---|---|
| `typer` | le CLI | Seule dépendance obligatoire. Chargée en ~70 ms, ce qui laisse `prepa --help` largement sous les 300 ms. |
| `pypdf` (extra `[index]`) | extraction du texte des PDF | Pur Python, aucun binaire système : `pdftotext` et `pandoc` sont absents du conteneur Crostini. En son absence, le module `index` **dégrade proprement** : le PDF est indexé sur son nom avec `extraction = 'sans_outil'`, un avertissement unique en fin de scan, aucun plantage. |
| `sympy` | génération et **correction** des exercices de calcul | La correction ne peut pas être une comparaison de chaînes : `5cos(5x+3)` et `5*cos(5*x+3)` sont la même réponse. sympy sert aussi de contrôle indépendant aux tests, qui recalculent chaque réponse par une seconde voie. Jamais importé au démarrage : `prepa --help` ne le charge pas. |
| `anthropic` (extra `llm`) | appels au modele de langage | Isole dans `prepa/llm.py`, le seul fichier du projet qui l'importe — un test le verifie. Necessaire a `anki proposer` seul ; sans lui, le reste de l'outil fonctionne et la commande explique quoi installer. |
| `genanki` (extra `anki`) | ecriture des paquets `.apkg` | Format Anki natif, avec `guid` stable. Chargee au moment de l'export, jamais au demarrage. |
| `feedparser` (extra `anglais`) | lecture des flux RSS | Pur Python. Chargee au moment de recuperer les flux, jamais au demarrage. |
| `pytest` (extra `dev`) | tests | Développement uniquement. Les tirages massifs du module `calcul` sont marqués `lent` : `pytest -m "not lent"` pour la boucle rapide. |

Tout le reste vient de la bibliothèque standard : `sqlite3` (sans ORM),
`tomllib`, `unicodedata`, `pathlib`. Aucun accès réseau nulle part.

---

## Deux architectures dans le meme depot

Les modules de la phase 1 (`chapitres`, `carnet`, `colles`, `indexation`)
melangent la logique et l'affichage. Ceux qui ont suivi (`calcul`, `anki`) les
separent : `logique.py` ne contient aucun `print` et retourne des donnees,
`__init__.py` n'ecrit aucune requete SQL et se contente d'afficher.

Ce n'est pas un caprice : `tests/test_architecture.py` le verifie sur les
modules recents (`anki`, `anglais`, `citations`), et pas sur les anciens. La separation est venue de
l'exigence de testabilite — un test ne peut pas lire un terminal — et les
modules ecrits sous cette contrainte sont reutilisables tels quels. Reecrire
la phase 1 pour s'y conformer couterait cher et ne rapporterait rien : l'outil
marche.

## Ajouter un exercice de calcul

Un template = un fichier dans `prepa/calcul/templates/`, et rien d'autre à
modifier : le registre le découvre tout seul. Le fichier déclare une classe
héritant de `TemplateBase` qui fournit cinq méthodes — comment tirer les
paramètres, comment écrire l'énoncé, la réponse par la formule connue
(`_reponse`), la même réponse recalculée **par un autre chemin** (`_verite`),
et les cas dégénérés à exclure.

Les deux voies de calcul ne sont pas une redondance : les tests comparent mille
tirages de l'une à l'autre, ce qui n'a de sens que si elles ne partagent pas
leur calcul. Une dérivée est construite terme à terme d'un côté, et confiée à
`sympy.diff` de l'autre ; un système linéaire est fabriqué à partir de sa
solution, et résolu par sympy.

## Limites assumées

- **Regroupement des sujets de colle.** `colles themes` regroupe par chapitre
  quand il est renseigné, sinon par normalisation textuelle simple :
  minuscules, sans accents, sans ponctuation, mots vides français retirés,
  mots restants triés. Donc `"Suites adjacentes"` et `"suites adjacentes !"`
  se regroupent, mais `"optique : lentilles minces"` et `"lentilles minces"`
  restent deux thèmes distincts. Aucun clustering sémantique, aucun LLM : le
  remède est de renseigner `--chap`, qui prime toujours sur le texte.
- **Recherche sans FTS5.** Si le SQLite local n'a pas FTS5, la recherche
  retombe sur `LIKE`, plus lente et sans classement par pertinence. La
  détection est faite une fois, à la migration `004`.
- **Accents dans la recherche.** Aucune limite : `integration`, `intégration`
  et `INTEGRATION` trouvent les mêmes documents. L'index est construit sur une
  projection sans accents du texte (`documents_contenu.contenu_sa`), et la
  requête est repliée de la même façon. Le texte affiché, lui, garde ses
  accents. Si l'index venait à dériver — une écriture faite hors de l'outil —
  `prepa index reconstruire` le refait à partir du contenu en base.
- **Suppression d'un chapitre.** Elle est refusée s'il est référencé, sauf
  `--force`. Avec `--force`, aucune erreur ni colle n'est détruite : leur
  chapitre passe simplement à vide.

---

## Structure

```
prepa/
├── cli.py           racine Typer, montage dynamique des modules
├── db.py            connexion, migrations (PRAGMA user_version), helpers
├── util.py          dates, durées, accents, tableaux
├── chapitres.py     module pivot
├── carnet.py        carnet d'erreurs
├── colles.py        colles et thèmes récurrents
├── indexation.py    index des documents
├── llm.py           appels au modele — le seul fichier important anthropic
├── apkg.py          ecriture des paquets Anki — le verrou d'export, en un seul exemplaire
├── prompts/         les prompts, en .txt : aucun n'est ecrit en Python
├── anki/            cartes Anki
│   ├── __init__.py  CLI seul : aucune requete SQL
│   └── logique.py   metier seul : aucun affichage, le SQL regroupe en tete
├── anglais/         digest de presse anglophone
├── citations/       citations de lecture, saisie manuelle
├── web/             interface graphique
│   ├── __init__.py  CLI : demarrer, arreter, etat, installer
│   ├── serveur.py   http.server, jeton, fichiers statiques
│   ├── api.py       une fonction par route ; appelle logique.py, jamais de SQL
│   └── static/      index.html, app.js, style.css — rien d'autre
├── calcul/          entrainement au calcul
│   ├── base.py      l'item, le contrat des templates, l'analyse de la saisie
│   ├── registre.py  decouverte automatique des templates
│   ├── moteur.py    ponderation, boucle chronometree, persistance
│   └── templates/   un fichier par template, 15 pour l'instant
└── migrations/      001 à 010, appliquées dans l'ordre, jamais modifiées
```

Supprimer le fichier d'un module le retire du CLI et ne casse rien d'autre :
c'est vérifié par `tests/test_modularite.py`. Seule exception, assumée :
`chapitres.py` est le pivot, les autres modules l'importent, donc le retirer
les retire aussi — proprement, sans plantage.
