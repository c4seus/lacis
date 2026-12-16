---
title: Vérifier les gels des avoirs
description: "Comparer les personnes et les entreprises d'une enquête au registre national des gels, lire la confiance d'une correspondance, décider, et retrouver ces vérifications dans la fiche et le rapport."
---

Lacis compare les personnes et les entreprises de votre enquête à la [copie locale du registre national des gels](/lacis/guide/registre-des-gels/). Le registre ne donne pas d'identifiant commun avec le registre des entreprises : la comparaison repose sur des noms, et un nom ne suffit pas à désigner une personne. Une correspondance est donc une piste, jamais un fait. Comme pour les [homonymes](/lacis/guide/homonymes/), Lacis donne sa confiance et ses raisons, mais c'est vous qui décidez.

## Avant de vérifier

Mettez le registre à jour dans **Édition › Sources…**. Tant qu'aucune copie n'est téléchargée, la section « Gels des avoirs à vérifier » de la colonne « À examiner » le rappelle, et aucune entité n'est comparée.

La comparaison se fait sur votre ordinateur, à chaque mise à jour de l'enquête et à chaque nouvelle publication téléchargée : aucun nom n'est envoyé à la DG Trésor.

## Ce que Lacis compare

Une **personne** de l'enquête est comparée aux personnes physiques du registre :

- **son nom** : le même nom de famille, avec les mêmes prénoms, des prénoms dont les uns commencent les autres, comme « Jean » et « Jean Pierre », ou des prénoms inconnus d'un côté. Le nom complet d'une fiche publiée sans prénom, et chacun de ses alias, comptent aussi, quel que soit l'ordre des mots ;
- **sa date de naissance** : le registre national des entreprises ne donne que le mois et l'année. Une fiche qui donne une autre date de naissance n'est pas proposée, même avec le même nom : c'est un homonyme. Quand la fiche ne donne que l'année, seule l'année est comparée ;
- **sa nationalité** : le registre des entreprises écrit « Française », le registre des gels « FRANCE ». Lacis rapproche les deux pour les pays les plus courants. Une nationalité qu'il ne sait pas rapprocher, ou qui manque d'un côté, ne compte ni pour ni contre.

Une **entreprise** est comparée aux personnes morales du registre :

- **sa dénomination**, sans sa forme juridique comme SAS, SARL ou Ltd, et les alias de la fiche ;
- **son SIREN**, quand la fiche du registre en cite un dans ses identifiants. Une fiche qui cite un autre SIREN n'est pas proposée, même avec la même dénomination.

Une entreprise dont la dénomination n'est pas diffusible n'est comparée que sur son SIREN. Une entreprise étrangère, qui n'a pas de SIREN, n'est comparée que sur sa dénomination. Les navires du registre ne sont comparés à rien.

## Lire le degré de confiance

Pour une personne :

- **Certain** : mêmes noms, même mois de naissance et même nationalité ;
- **Probable** : mêmes noms et même mois de naissance, avec une nationalité différente ou inconnue ; ou mêmes noms, même année de naissance quand la fiche ne donne que l'année, et même nationalité ;
- **Faible** : tout le reste. Une correspondance sur le seul nom n'est jamais plus que faible.

Pour une entreprise :

- **Certain** : même SIREN et même dénomination ;
- **Probable** : même SIREN, sous une autre dénomination ou une dénomination non diffusée ;
- **Faible** : même dénomination, sans SIREN à comparer.

## Décider

Chaque correspondance rejoint les « Gels des avoirs à vérifier » de la colonne « À examiner ». Sa ligne donne l'entité de l'enquête et le nom de la fiche du registre, la confiance, les raisons, la mesure, avec son régime et la date du premier acte qui l'a prise, et le numéro de la fiche.

Avant de décider, lisez la fiche de l'entité, et ouvrez celle du registre sur le site de la DG Trésor. Puis choisissez **Même personne** ou **Personne différente**, ou pour une entreprise **Même entreprise** ou **Entreprise différente**. La décision est enregistrée dans l'enquête avec sa date, la fiche du registre telle qu'elle était publiée et la date de cette publication. La correspondance quitte la liste et n'y revient plus, même après une nouvelle mise à jour du registre.

<kbd>Ctrl</kbd>+<kbd>Z</kbd> annule la décision tant que l'enquête reste ouverte, et <kbd>Ctrl</kbd>+<kbd>Maj</kbd>+<kbd>Z</kbd> la rejoue.

## Dans la fiche de l'entité

Une entité dont la correspondance est confirmée porte le badge « Gel des avoirs » en tête de sa fiche. Sa section « Gel des avoirs », la première de la fiche, liste vos décisions, les correspondances confirmées d'abord :

- « Visée par une mesure de gel » ou « Correspondance écartée », avec le nom de la fiche du registre ;
- le régime de la mesure, comme « UE Ukraine intégrité territoriale » ;
- l'acte qui l'a prise et sa date, et le numéro de la fiche dans la publication du registre comparée ;
- la date de la décision.

Le bouton **Fiche du registre** ouvre la fiche sur le site de la DG Trésor. Le bouton **Retirer** défait la décision, quelle que soit sa date : la correspondance revient parmi les gels à vérifier, et <kbd>Ctrl</kbd>+<kbd>Z</kbd> la rétablit.

## Dans le rapport

Le [rapport](/lacis/guide/exports/#le-rapport-markdown) a une section « Gels des avoirs ». Elle donne la publication du registre comparée, la date de son téléchargement et l'empreinte SHA-256 de la réponse conservée, et le nombre de personnes et d'entreprises comparées. Puis elle liste les correspondances confirmées, celles que vous avez écartées et celles qui attendent votre décision, chacune avec la fiche du registre et sa mesure.

Le rapport ne dit jamais qu'une entité est libre de toute mesure de gel. Quand aucune correspondance n'est trouvée, il le dit, en rappelant que la comparaison s'arrête aux noms, aux dates de naissance, aux nationalités et aux SIREN publiés. Ses réserves donnent la date de la publication comparée, nomment les entités qui n'ont pas été comparées, faute de copie du registre ou de nom à comparer, et celles qui ne l'ont été que sur leur SIREN, et comptent les correspondances qui attendent une décision.

## Les limites de la comparaison

- **Seuls les noms en alphabet latin sont comparés.** Un alias écrit en cyrillique ou en arabe ne rapproche aucune entité.
- **Une décision vaut pour une fiche du registre.** Si la DG Trésor publie une nouvelle fiche pour la même personne, elle est proposée à nouveau.
- **Chaque personne du graphe est comparée seule.** Deux homonymes reconnus comme la même personne restent deux entités, et chacune reçoit ses propres correspondances.
- **La copie a une date.** Une mesure publiée après votre dernière mise à jour n'est pas dans votre copie : mettez le registre à jour avant de produire un rapport.
