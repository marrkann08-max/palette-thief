# Real photographs

100 photos from Wikimedia Commons' Quality images, all public domain or CC0, chosen at random and frozen in [photo_set.json](photo_set.json) (see [photo_set.py](photo_set.py) for how). Each is scored at most 512 pixels across. Python 3.14.5, NumPy 2.5.5, Pillow 13.0.0, scikit-learn 1.10.0, colorthief 0.2.1, on Windows with an AMD Ryzen 7 5825U with Radeon Graphics.

Numbers after ± are the half-width of a 95% bootstrap confidence interval over the photos.

## Palettes

Each method's palette redraws the photo: every pixel takes its closest palette colour, judged by CIEDE2000, and the score is the mean CIEDE2000 left over (lower is better; about 1 is the smallest difference people notice). Every method is scored the same way, so the comparison is of palettes alone. "Palette Thief closer on" is the share of photos where Palette Thief's palette leaves less error than that method's. "Vivid colours" is the same score on each photo's most colourful 2% of pixels, which area-weighted palettes tend to leave out. Time is one run per photo at 6 colours.

| Method | 6 colours | 10 colours | Palette Thief closer on (6 / 10) | Vivid colours (6) | Time per photo |
| --- | --- | --- | --- | --- | --- |
| scikit-learn KMeans in Lab | **5.42 ± 0.32** | **4.27 ± 0.25** | 44% / 40% | 7.93 ± 0.68 | 95 ms |
| **Palette Thief (k-means++ in Lab)** | 5.48 ± 0.33 | 4.31 ± 0.26 |  | 7.80 ± 0.69 | 53 ms |
| scikit-learn KMeans in RGB | 5.58 ± 0.34 | 4.43 ± 0.27 | 60% / 68% | 9.69 ± 1.01 | 10 ms |
| Palette Thief, clustering in RGB | 5.59 ± 0.35 | 4.48 ± 0.28 | 63% / 71% | 9.56 ± 0.91 | 53 ms |
| Palette Thief, clustering in OKLab | 5.70 ± 0.34 | 4.53 ± 0.28 | 73% / 81% | 10.41 ± 1.07 | 56 ms |
| Palette Thief, vivid 0.5 | 5.76 ± 0.38 | 4.51 ± 0.29 | 80% / 82% | 6.34 ± 0.54 | 164 ms |
| Pillow fast octree | 6.03 ± 0.35 | 4.86 ± 0.28 | 90% / 97% | 11.66 ± 1.46 | 9 ms |
| Palette Thief, vivid 1 | 6.29 ± 0.44 | 4.89 ± 0.33 | 94% / 95% | **5.50 ± 0.47** | 161 ms |
| Pillow median cut | 6.57 ± 0.36 | 5.29 ± 0.31 | 97% / 100% | 13.36 ± 1.32 | 130 ms |
| colorthief (modified median cut) | 7.57 ± 0.38 | 5.83 ± 0.29 | 100% / 100% | 10.69 ± 1.05 | 352 ms |
| Pillow maximum coverage | 12.50 ± 0.66 | 9.87 ± 0.56 | 100% / 100% | 11.69 ± 1.00 | 47 ms |

Per photo, 6 colours:

| Photo | scikit-learn KMeans in Lab | Palette Thief | scikit-learn KMeans in RGB | Palette Thief, clustering in RGB | Palette Thief, clustering in OKLab | Palette Thief, vivid 0.5 | Pillow fast octree | Palette Thief, vivid 1 | Pillow median cut | colorthief | Pillow maximum coverage |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| [(Albi) Sous-Bois (Le Huelgoate) - Paul Sérusier (1](https://commons.wikimedia.org/wiki/File:(Albi)_Sous-Bois_(Le_Huelgoate)_-_Paul_S%C3%A9rusier_(1892)_MTL.inv.392.jpg) | 7.48 | 7.48 | 7.48 | 7.76 | **7.36** | 7.73 | 7.88 | 8.31 | 7.75 | 9.77 | 16.40 |
| [1961 Hino BH15.jpg](https://commons.wikimedia.org/wiki/File:1961_Hino_BH15.jpg) | **6.45** | 6.98 | 6.53 | 7.23 | 6.53 | 7.24 | 6.73 | 7.94 | 7.22 | 7.49 | 11.23 |
| [1978 Triumph Spitfire 1500 TC pic1.JPG](https://commons.wikimedia.org/wiki/File:1978_Triumph_Spitfire_1500_TC_pic1.JPG) | 5.36 | 5.36 | **5.19** | 5.40 | 5.47 | 6.13 | 5.49 | 6.74 | 5.96 | 6.43 | 12.28 |
| [1998-2000 Toyota Estima rear.jpg](https://commons.wikimedia.org/wiki/File:1998-2000_Toyota_Estima_rear.jpg) | **5.53** | 5.55 | 5.57 | 5.56 | 5.70 | 6.19 | 6.54 | 6.91 | 7.93 | 6.89 | 10.32 |
| [2004-2005 Nissan Civilian Jichiro.jpg](https://commons.wikimedia.org/wiki/File:2004-2005_Nissan_Civilian_Jichiro.jpg) | 7.37 | 7.36 | 7.58 | 7.65 | 7.65 | 7.49 | **7.34** | 8.09 | 8.09 | 8.47 | 13.14 |
| [2011-07-08 Гатчина, памятник Павлу I (6) (cut).jpg](https://commons.wikimedia.org/wiki/File:2011-07-08_%D0%93%D0%B0%D1%82%D1%87%D0%B8%D0%BD%D0%B0,_%D0%BF%D0%B0%D0%BC%D1%8F%D1%82%D0%BD%D0%B8%D0%BA_%D0%9F%D0%B0%D0%B2%D0%BB%D1%83_I_(6)_(cut).jpg) | 3.56 | 3.57 | 3.57 | 3.57 | **3.51** | 3.78 | 3.67 | 3.77 | 4.55 | 4.93 | 10.02 |
| [20180512 B-1B Lancer Dyess AFB Air Show 2018 1.jpg](https://commons.wikimedia.org/wiki/File:20180512_B-1B_Lancer_Dyess_AFB_Air_Show_2018_1.jpg) | **2.76** | 2.76 | 2.78 | 2.87 | 3.60 | 2.81 | 2.88 | 2.96 | 4.72 | 10.13 | 9.79 |
| [20180512 C-7 Caribou Dyess AFB Air Show 2018 6.jpg](https://commons.wikimedia.org/wiki/File:20180512_C-7_Caribou_Dyess_AFB_Air_Show_2018_6.jpg) | 2.90 | **2.87** | 3.02 | 2.90 | 2.89 | 2.94 | 3.08 | 3.12 | 5.27 | 4.47 | 9.82 |
| [20180512 F-16 Demonstration Dyess AFB Air Show 201](https://commons.wikimedia.org/wiki/File:20180512_F-16_Demonstration_Dyess_AFB_Air_Show_2018_34.jpg) | 1.62 | **1.49** | 1.65 | 1.72 | 1.74 | 1.55 | 1.91 | 1.52 | 2.43 | 2.08 | 14.31 |
| [2024 Ołdrzychowice Kłodzkie, panorama (2).jpg](https://commons.wikimedia.org/wiki/File:2024_O%C5%82drzychowice_K%C5%82odzkie,_panorama_(2).jpg) | 7.05 | **7.05** | 7.40 | 7.40 | 7.57 | 7.11 | 8.32 | 8.23 | 7.85 | 9.22 | 19.82 |
| [2024 Ołdrzychowice Kłodzkie, zniszczenia po powodz](https://commons.wikimedia.org/wiki/File:2024_O%C5%82drzychowice_K%C5%82odzkie,_zniszczenia_po_powodzi_(02).jpg) | **6.70** | 6.72 | 7.46 | 7.42 | 7.38 | 6.87 | 7.46 | 7.13 | 7.53 | 9.25 | 13.79 |
| [30b Sammlung Eybl USA James Montgomery Flagg (1877](https://commons.wikimedia.org/wiki/File:30b_Sammlung_Eybl_USA_James_Montgomery_Flagg_(1877-1960)_I_want_you_for_U.S._Army._1917._101_x_76_cm._(Coll..Nr._3116).jpg) | 5.64 | 5.18 | **5.16** | 5.34 | 5.52 | 5.43 | 6.31 | 5.85 | 7.42 | 7.42 | 12.43 |
| [Amadou Dicko.jpg](https://commons.wikimedia.org/wiki/File:Amadou_Dicko.jpg) | 4.63 | **4.62** | 4.64 | 4.65 | 5.99 | 5.05 | 5.52 | 5.28 | 6.49 | 8.06 | 18.96 |
| [Berlin - Altes Museum 7612.jpg](https://commons.wikimedia.org/wiki/File:Berlin_-_Altes_Museum_7612.jpg) | 5.73 | **5.73** | 5.73 | 5.73 | 6.52 | 5.74 | 6.54 | 5.93 | 6.08 | 9.24 | 10.32 |
| [Berlin-Straßenbahn Droschke 2 Mark.jpg](https://commons.wikimedia.org/wiki/File:Berlin-Stra%C3%9Fenbahn_Droschke_2_Mark.jpg) | 4.41 | 4.63 | **4.40** | 4.40 | 4.54 | 4.50 | 4.69 | 4.79 | 5.29 | 6.15 | 10.80 |
| [Blick auf das Bahnbetriebsgelände in Tübingen.jpg](https://commons.wikimedia.org/wiki/File:Blick_auf_das_Bahnbetriebsgel%C3%A4nde_in_T%C3%BCbingen.jpg) | 6.69 | 6.95 | **6.68** | 7.33 | 7.12 | 6.82 | 7.21 | 7.98 | 7.04 | 7.97 | 11.05 |
| [Boy cycling home after shopping at the bodega, Mar](https://commons.wikimedia.org/wiki/File:Boy_cycling_home_after_shopping_at_the_bodega,_Margarita_Island.jpg) | 7.42 | **7.26** | 7.70 | 7.70 | 7.81 | 7.66 | 7.66 | 8.73 | 8.04 | 9.60 | 18.24 |
| [Chalon-sur-Saône - Place de l'Hôtel-de-Ville - Mus](https://commons.wikimedia.org/wiki/File:Chalon-sur-Sa%C3%B4ne_-_Place_de_l%27H%C3%B4tel-de-Ville_-_Mus%C3%A9e_Denon_-_Diane_de_Gabies.jpg) | 4.63 | 4.64 | 5.38 | 5.30 | 5.67 | 4.71 | 5.50 | **4.62** | 6.36 | 6.86 | 9.43 |
| [Checker Taxi Madison Sq jeh.jpg](https://commons.wikimedia.org/wiki/File:Checker_Taxi_Madison_Sq_jeh.jpg) | **5.96** | 6.71 | 6.37 | 6.06 | 5.97 | 6.95 | 6.26 | 9.77 | 8.64 | 9.02 | 14.43 |
| [Chiesa di Ognissanti, Trani 09.jpg](https://commons.wikimedia.org/wiki/File:Chiesa_di_Ognissanti,_Trani_09.jpg) | 2.61 | 2.61 | 2.62 | **2.51** | 2.52 | 2.61 | 2.92 | 2.62 | 2.80 | 4.26 | 16.92 |
| [Chimenea,Alcalá de Guadaira2-Sevilla.JPG](https://commons.wikimedia.org/wiki/File:Chimenea,Alcal%C3%A1_de_Guadaira2-Sevilla.JPG) | 6.97 | **6.72** | 7.12 | 6.81 | 8.71 | 7.04 | 7.27 | 8.95 | 9.47 | 9.63 | 13.93 |
| [Chimú gold head and ear dress.jpg](https://commons.wikimedia.org/wiki/File:Chim%C3%BA_gold_head_and_ear_dress.jpg) | 2.84 | **2.84** | 3.01 | 3.02 | 3.18 | 2.98 | 3.38 | 3.23 | 4.89 | 4.42 | 4.49 |
| [Colosseum largeur Rome Italy.jpg](https://commons.wikimedia.org/wiki/File:Colosseum_largeur_Rome_Italy.jpg) | 4.99 | **4.99** | 5.01 | 4.99 | 5.00 | 5.24 | 7.98 | 5.64 | 7.72 | 6.05 | 12.77 |
| [Corcovado National Park, Costa RIca 02.jpg](https://commons.wikimedia.org/wiki/File:Corcovado_National_Park,_Costa_RIca_02.jpg) | **6.82** | 7.15 | 6.88 | 7.27 | 7.52 | 7.27 | 8.15 | 7.94 | 8.02 | 9.68 | 13.25 |
| [Education too expensive? Try ignorance, demonstrat](https://commons.wikimedia.org/wiki/File:Education_too_expensive%3F_Try_ignorance,_demonstration_against_the_De_Wever_Government_in_Brussels,_March_12,_2026.jpg) | 8.34 | 8.96 | 8.78 | 8.60 | 8.54 | 9.55 | **8.30** | 11.85 | 8.65 | 9.74 | 15.56 |
| [Eglise d'Abère.JPG](https://commons.wikimedia.org/wiki/File:Eglise_d%27Ab%C3%A8re.JPG) | **4.93** | 4.94 | 5.18 | 5.41 | 5.44 | 5.00 | 5.17 | 5.33 | 6.28 | 6.74 | 12.59 |
| [Fernão Vaz Dourado 1570-1.jpg](https://commons.wikimedia.org/wiki/File:Fern%C3%A3o_Vaz_Dourado_1570-1.jpg) | 5.65 | 5.65 | 5.90 | **5.63** | 5.90 | 6.25 | 7.25 | 6.35 | 6.65 | 7.00 | 12.79 |
| [Frederik 7 Christiansborgplads Copenhagen Denmark.](https://commons.wikimedia.org/wiki/File:Frederik_7_Christiansborgplads_Copenhagen_Denmark.jpg) | 4.70 | **4.70** | 4.83 | 5.06 | 5.12 | 4.73 | 5.33 | 4.88 | 6.17 | 5.71 | 9.02 |
| [GPIB Kabel.jpg](https://commons.wikimedia.org/wiki/File:GPIB_Kabel.jpg) | 4.24 | **4.24** | 4.28 | 4.27 | 4.72 | 4.32 | 4.66 | 4.73 | 6.00 | 5.82 | 6.64 |
| [Galba aureus Gallica 9436 avers.jpg](https://commons.wikimedia.org/wiki/File:Galba_aureus_Gallica_9436_avers.jpg) | 2.38 | 2.72 | **2.37** | 2.37 | 2.41 | 2.51 | 2.42 | 2.95 | 3.01 | 9.08 | 6.79 |
| [Galápagos land iguana (Conolophus subcristatus) Ju](https://commons.wikimedia.org/wiki/File:Gal%C3%A1pagos_land_iguana_(Conolophus_subcristatus)_July_2025.jpg) | **6.44** | 6.46 | 7.96 | 6.95 | 7.54 | 6.62 | 7.36 | 7.33 | 7.83 | 8.60 | 13.34 |
| [Gartenpflanzen 2012-09-01-0296.jpg](https://commons.wikimedia.org/wiki/File:Gartenpflanzen_2012-09-01-0296.jpg) | 7.09 | 6.93 | 6.80 | 6.79 | **6.55** | 7.01 | 8.09 | 7.13 | 9.71 | 10.13 | 24.40 |
| [George Washington statue, Boston Public Garden - D](https://commons.wikimedia.org/wiki/File:George_Washington_statue,_Boston_Public_Garden_-_DSC09328.JPG) | 4.04 | 4.04 | 4.21 | **4.03** | 4.07 | 4.11 | 4.55 | 4.38 | 4.47 | 6.09 | 13.50 |
| [Giradabo ferris wheel from atop Talaia del Tibidab](https://commons.wikimedia.org/wiki/File:Giradabo_ferris_wheel_from_atop_Talaia_del_Tibidabo,_Barcelona,_2023.jpg) | **7.58** | 8.22 | 9.02 | 8.21 | 7.93 | 8.91 | 8.35 | 10.93 | 8.53 | 9.82 | 16.48 |
| [Gotthard-IR Gurtnellen.jpg](https://commons.wikimedia.org/wiki/File:Gotthard-IR_Gurtnellen.jpg) | **6.76** | 7.56 | 7.90 | 7.77 | 7.49 | 7.67 | 7.93 | 8.61 | 10.35 | 8.76 | 15.61 |
| [Grafite em Belford Roxo.jpg](https://commons.wikimedia.org/wiki/File:Grafite_em_Belford_Roxo.jpg) | 6.68 | 6.27 | 6.89 | 7.93 | 6.94 | 6.29 | **6.27** | 6.35 | 8.40 | 8.32 | 15.36 |
| [Grave of the Hagi-Panteli Family in the Bellu Ceme](https://commons.wikimedia.org/wiki/File:Grave_of_the_Hagi-Panteli_Family_in_the_Bellu_Cemetery_in_Bucharest,_Romania_(07).jpg) | 4.40 | 4.05 | 3.94 | **3.94** | 4.26 | 4.19 | 4.30 | 4.60 | 4.53 | 5.68 | 11.11 |
| [Grave of the Stoicescu and San-Marin Families in t](https://commons.wikimedia.org/wiki/File:Grave_of_the_Stoicescu_and_San-Marin_Families_in_the_Bellu_Cemetery_in_Bucharest,_Romania_(07).jpg) | 3.68 | **3.68** | 3.71 | 3.71 | 3.71 | 3.75 | 4.28 | 3.86 | 4.58 | 5.47 | 9.91 |
| [Hadrian's Wall west of Housesteads 3.jpg](https://commons.wikimedia.org/wiki/File:Hadrian%27s_Wall_west_of_Housesteads_3.jpg) | 5.01 | 5.01 | 5.02 | 5.01 | **5.01** | 5.03 | 5.36 | 5.15 | 5.46 | 5.73 | 12.90 |
| [Halle (Saale), Georg-Friedrich-Händel-Denkmal (Okt](https://commons.wikimedia.org/wiki/File:Halle_(Saale),_Georg-Friedrich-H%C3%A4ndel-Denkmal_(Oktober_2026).jpg) | **4.42** | 4.43 | 4.47 | 4.66 | 4.52 | 5.00 | 4.55 | 4.76 | 7.21 | 6.84 | 8.30 |
| [Halle, Hafenbahnbrücke (April 2026) 6.jpg](https://commons.wikimedia.org/wiki/File:Halle,_Hafenbahnbr%C3%BCcke_(April_2026)_6.jpg) | **7.38** | 7.46 | 7.89 | 7.47 | 8.36 | 7.65 | 8.04 | 8.01 | 8.81 | 10.15 | 14.15 |
| [Hohegeiß (September 2025) 2.jpg](https://commons.wikimedia.org/wiki/File:Hohegei%C3%9F_(September_2025)_2.jpg) | **8.68** | 8.68 | 9.05 | 9.09 | 9.06 | 9.39 | 9.33 | 10.19 | 9.32 | 10.03 | 15.68 |
| [Israel Masada BW 12.JPG](https://commons.wikimedia.org/wiki/File:Israel_Masada_BW_12.JPG) | 4.59 | 4.59 | **4.45** | 4.45 | 4.86 | 4.82 | 8.05 | 4.51 | 7.43 | 6.26 | 8.57 |
| [Jangdokdae in Naganeupseong 02.jpg](https://commons.wikimedia.org/wiki/File:Jangdokdae_in_Naganeupseong_02.jpg) | **6.51** | 6.64 | 6.63 | 6.63 | 6.68 | 6.67 | 7.20 | 6.99 | 6.81 | 7.52 | 14.92 |
| [Japanese buddhist monk by Arashiyama cut.jpg](https://commons.wikimedia.org/wiki/File:Japanese_buddhist_monk_by_Arashiyama_cut.jpg) | 6.43 | **6.43** | 6.51 | 6.51 | 6.49 | 7.20 | 6.76 | 7.71 | 6.83 | 10.38 | 14.30 |
| [Juma Mosque (Khiva) 01.jpg](https://commons.wikimedia.org/wiki/File:Juma_Mosque_(Khiva)_01.jpg) | 7.42 | 7.42 | **7.29** | 7.73 | 8.02 | 7.34 | 8.41 | 7.56 | 8.56 | 8.45 | 15.55 |
| [Kafarnaum BW 11.JPG](https://commons.wikimedia.org/wiki/File:Kafarnaum_BW_11.JPG) | 5.25 | 5.41 | 5.16 | **5.16** | 5.19 | 5.73 | 5.89 | 5.98 | 5.33 | 7.51 | 13.29 |
| [Konstanzer Kirche Grabplatte (1).jpg](https://commons.wikimedia.org/wiki/File:Konstanzer_Kirche_Grabplatte_(1).jpg) | 3.25 | 3.24 | 3.25 | 3.25 | 3.28 | **3.23** | 3.84 | 3.50 | 3.91 | 4.06 | 9.59 |
| [Kutschen-Schlitten-China.jpg](https://commons.wikimedia.org/wiki/File:Kutschen-Schlitten-China.jpg) | 6.20 | **6.19** | 6.25 | 6.24 | 6.70 | 8.66 | 6.99 | 9.05 | 7.97 | 8.78 | 13.44 |
| [Lacerta agilis (Vatekov, 2001-07-07).jpg](https://commons.wikimedia.org/wiki/File:Lacerta_agilis_(Vatekov,_2001-07-07).jpg) | 5.58 | 5.58 | 5.40 | **5.40** | 5.45 | 5.73 | 5.80 | 6.71 | 5.65 | 7.12 | 14.94 |
| [Landshark Premium Island Style Lager, Canada (Fren](https://commons.wikimedia.org/wiki/File:Landshark_Premium_Island_Style_Lager,_Canada_(French_side),_2026-02-13.jpg) | 3.68 | 3.83 | 3.58 | **3.57** | 3.80 | 4.15 | 3.96 | 6.22 | 6.87 | 8.00 | 6.11 |
| [Les Amoureux, Nattier, HuW14, Alte Pinakothek Muni](https://commons.wikimedia.org/wiki/File:Les_Amoureux,_Nattier,_HuW14,_Alte_Pinakothek_Munich.jpg) | 6.73 | **6.66** | 7.02 | 7.30 | 7.35 | 6.97 | 7.01 | 7.21 | 7.18 | 9.57 | 11.62 |
| [Lichtinstallation DU-Nord tagsüber.JPG](https://commons.wikimedia.org/wiki/File:Lichtinstallation_DU-Nord_tags%C3%BCber.JPG) | 2.68 | 2.68 | 2.68 | **2.68** | 2.71 | 2.68 | 3.00 | 3.21 | 5.33 | 3.14 | 7.75 |
| [Linie 66 Reumannplatz 1.JPG](https://commons.wikimedia.org/wiki/File:Linie_66_Reumannplatz_1.JPG) | 8.11 | **7.62** | 7.71 | 7.75 | 7.76 | 8.98 | 8.77 | 10.48 | 8.45 | 9.76 | 16.90 |
| [Living Statue 2016 G01.jpg](https://commons.wikimedia.org/wiki/File:Living_Statue_2016_G01.jpg) | 6.19 | 6.21 | 6.69 | 6.65 | 6.57 | **6.19** | 6.67 | 6.67 | 6.83 | 8.03 | 14.76 |
| [Marktbreit BW 9.jpg](https://commons.wikimedia.org/wiki/File:Marktbreit_BW_9.jpg) | **6.61** | 7.23 | 6.68 | 6.68 | 6.69 | 7.24 | 6.73 | 7.77 | 7.30 | 7.95 | 13.06 |
| [Misquamicut Beach, RI 2010-08-06.JPG](https://commons.wikimedia.org/wiki/File:Misquamicut_Beach,_RI_2010-08-06.JPG) | 4.90 | 4.91 | **4.72** | 4.84 | 5.01 | 5.25 | 6.58 | 6.13 | 5.64 | 8.07 | 16.15 |
| [Morgan House Kalimpong Testimonial of famous Actor](https://commons.wikimedia.org/wiki/File:Morgan_House_Kalimpong_Testimonial_of_famous_Actor_Nargis_and_Sunil_Dutt.jpg) | 5.92 | 5.82 | 5.89 | **5.75** | 6.19 | 6.09 | 6.63 | 6.73 | 7.37 | 8.53 | 13.87 |
| [Moscow 2026-07-22 31.jpg](https://commons.wikimedia.org/wiki/File:Moscow_2026-07-22_31.jpg) | 7.29 | 7.08 | **7.00** | 7.00 | 7.02 | 7.64 | 7.41 | 8.91 | 7.64 | 8.91 | 17.90 |
| [Moscow 2026-07-22 57.jpg](https://commons.wikimedia.org/wiki/File:Moscow_2026-07-22_57.jpg) | **6.35** | 6.36 | 6.46 | 6.46 | 6.59 | 6.55 | 6.92 | 6.77 | 6.83 | 9.40 | 12.89 |
| [Moss on a cement tile.jpg](https://commons.wikimedia.org/wiki/File:Moss_on_a_cement_tile.jpg) | **7.26** | 7.26 | 7.70 | 7.68 | 7.67 | 8.06 | 7.77 | 8.64 | 8.07 | 9.11 | 18.30 |
| [Mount Vesuvius from Torre del Greco.jpg](https://commons.wikimedia.org/wiki/File:Mount_Vesuvius_from_Torre_del_Greco.jpg) | **3.06** | 3.16 | 3.71 | 3.72 | 3.72 | 3.12 | 3.36 | 3.20 | 3.58 | 4.14 | 6.58 |
| [Mountain laurel flowers, Capen Hill 2026-06-21.jpg](https://commons.wikimedia.org/wiki/File:Mountain_laurel_flowers,_Capen_Hill_2026-06-21.jpg) | **5.71** | 6.05 | 6.11 | 6.12 | 6.02 | 6.51 | 6.54 | 7.67 | 6.41 | 8.87 | 10.31 |
| [Nacer Bouhanni au matin de la première étape du To](https://commons.wikimedia.org/wiki/File:Nacer_Bouhanni_au_matin_de_la_premi%C3%A8re_%C3%A9tape_du_Tour_de_l%27Ain_2021_(2).jpg) | 4.00 | 4.01 | **3.99** | 4.02 | 4.02 | 4.09 | 4.23 | 4.14 | 4.25 | 5.03 | 13.91 |
| [Napoli - Maschio Angioino 5820.jpg](https://commons.wikimedia.org/wiki/File:Napoli_-_Maschio_Angioino_5820.jpg) | 3.96 | 3.94 | **3.86** | 3.86 | 4.15 | 4.09 | 4.13 | 4.12 | 4.59 | 4.44 | 8.22 |
| [Panoramic view of San Carlos Island, Zulia State.j](https://commons.wikimedia.org/wiki/File:Panoramic_view_of_San_Carlos_Island,_Zulia_State.jpg) | 4.10 | 4.10 | 4.24 | 4.24 | 4.43 | **3.97** | 4.61 | 4.01 | 6.39 | 8.17 | 9.20 |
| [Parc du réservoir Beaudet 4.jpg](https://commons.wikimedia.org/wiki/File:Parc_du_r%C3%A9servoir_Beaudet_4.jpg) | **4.62** | 4.62 | 4.94 | 4.90 | 5.13 | 4.69 | 5.61 | 4.82 | 5.16 | 8.65 | 12.80 |
| [Paris - Musée d'Orsay 8487.jpg](https://commons.wikimedia.org/wiki/File:Paris_-_Mus%C3%A9e_d%27Orsay_8487.jpg) | 3.34 | **3.09** | 3.32 | 3.31 | 3.41 | 3.11 | 4.26 | 3.31 | 3.78 | 7.80 | 6.38 |
| [Paris 1er - Place du Châtelet - Fontaine du Palmie](https://commons.wikimedia.org/wiki/File:Paris_1er_-_Place_du_Ch%C3%A2telet_-_Fontaine_du_Palmier_-_Victoire_(Louis-Simon_Boizot)_01.jpg) | 2.90 | 2.90 | 3.00 | **2.64** | 3.01 | 2.68 | 2.76 | 3.49 | 4.68 | 3.61 | 4.75 |
| [Paris 8e - Palais de la découverte - La Poésie et ](https://commons.wikimedia.org/wiki/File:Paris_8e_-_Palais_de_la_d%C3%A9couverte_-_La_Po%C3%A9sie_et_la_Musique_(Raoul_Larche)_01.jpg) | 3.41 | 3.41 | 3.39 | **3.39** | 3.41 | 3.45 | 3.64 | 3.42 | 3.80 | 5.33 | 10.75 |
| [Paris Peynot Petit Palais.jpg](https://commons.wikimedia.org/wiki/File:Paris_Peynot_Petit_Palais.jpg) | 3.79 | 3.62 | **3.59** | 3.60 | 3.61 | 3.72 | 4.21 | 3.69 | 3.92 | 4.08 | 7.89 |
| [Pikisaari 20060402.JPG](https://commons.wikimedia.org/wiki/File:Pikisaari_20060402.JPG) | 6.22 | 6.22 | 6.52 | 6.95 | 6.48 | **6.18** | 6.28 | 6.75 | 6.87 | 7.23 | 15.56 |
| [Place Dominique Mayet à Pratz (Jura).JPG](https://commons.wikimedia.org/wiki/File:Place_Dominique_Mayet_%C3%A0_Pratz_(Jura).JPG) | 2.95 | **2.82** | 2.98 | 2.99 | 3.13 | 2.95 | 3.74 | 2.88 | 4.47 | 5.22 | 10.50 |
| [Port Crane Sevastopol 2008 G1.jpg](https://commons.wikimedia.org/wiki/File:Port_Crane_Sevastopol_2008_G1.jpg) | 5.97 | 5.97 | 6.29 | **5.86** | 6.22 | 6.18 | 7.33 | 6.60 | 7.51 | 9.51 | 11.15 |
| [Real and mythical animals, stemless kylix, Greek-C](https://commons.wikimedia.org/wiki/File:Real_and_mythical_animals,_stemless_kylix,_Greek-Corinthian,_c._590-580_BC,_terracotta_-_Blanton_Museum_of_Art_-_Austin,_Texas_-_DSC07661.jpg) | 4.99 | 4.99 | **4.90** | 4.90 | 5.17 | 5.14 | 5.43 | 5.40 | 6.36 | 6.36 | 11.41 |
| [Reformierte Kirche Scuol. 15-09-2023. (actm.) 02.j](https://commons.wikimedia.org/wiki/File:Reformierte_Kirche_Scuol._15-09-2023._(actm.)_02.jpg) | **5.75** | 6.59 | 6.62 | 6.71 | 6.79 | 6.97 | 5.94 | 7.06 | 7.27 | 7.68 | 14.63 |
| [Reformierte Kirche Scuol. 15-09-2023. (actm.) 04.j](https://commons.wikimedia.org/wiki/File:Reformierte_Kirche_Scuol._15-09-2023._(actm.)_04.jpg) | 3.55 | 3.52 | **3.48** | 3.51 | 3.52 | 3.83 | 4.06 | 4.12 | 3.86 | 5.86 | 8.29 |
| [Rowan sapling in Gullmarsskogen.jpg](https://commons.wikimedia.org/wiki/File:Rowan_sapling_in_Gullmarsskogen.jpg) | **5.31** | 5.31 | 6.19 | 6.18 | 5.55 | 6.07 | 6.08 | 6.30 | 5.98 | 8.04 | 15.07 |
| [SEAT Panda (C135 JGL) - 10 August 2025.jpg](https://commons.wikimedia.org/wiki/File:SEAT_Panda_(C135_JGL)_-_10_August_2025.jpg) | **5.69** | 5.69 | 6.02 | 5.92 | 6.38 | 6.42 | 6.48 | 7.69 | 6.76 | 9.34 | 14.36 |
| [Saint Gabriel Church (Connersville, Indiana) - sta](https://commons.wikimedia.org/wiki/File:Saint_Gabriel_Church_(Connersville,_Indiana)_-_stained_glass,_Immaculate_Conception.jpg) | 8.30 | **8.23** | 8.78 | 8.73 | 9.17 | 11.47 | 9.57 | 11.75 | 11.03 | 10.77 | 13.47 |
| [Saint Joseph Church (Macon, GA) - stained glass, S](https://commons.wikimedia.org/wiki/File:Saint_Joseph_Church_(Macon,_GA)_-_stained_glass,_Ss._Teresa_of_%C3%81vila_%26_Bridget_of_Kildare_-_detail,_St._Teresa_of_%C3%81vila.jpg) | 7.68 | 7.68 | 8.14 | 8.05 | **7.35** | 10.77 | 8.07 | 12.55 | 7.38 | 11.02 | 13.46 |
| [Saint Joseph Church (Macon, GA) - stained glass, S](https://commons.wikimedia.org/wiki/File:Saint_Joseph_Church_(Macon,_GA)_-_stained_glass,_Ss._Teresa_of_%C3%81vila_%26_Bridget_of_Kildare.jpg) | 8.20 | 8.13 | 7.86 | 7.86 | 8.30 | 9.88 | **7.81** | 11.97 | 8.48 | 9.97 | 12.30 |
| [Sega-Genesis-Mk2-Motherboard-01.jpg](https://commons.wikimedia.org/wiki/File:Sega-Genesis-Mk2-Motherboard-01.jpg) | **3.32** | 3.32 | 3.39 | 3.39 | 3.34 | 3.47 | 3.63 | 4.49 | 4.23 | 10.60 | 8.89 |
| [Sony Center Roof Berlin 2015.jpg](https://commons.wikimedia.org/wiki/File:Sony_Center_Roof_Berlin_2015.jpg) | **6.55** | 6.66 | 7.13 | 6.99 | 7.06 | 6.99 | 7.38 | 7.98 | 8.27 | 7.53 | 13.34 |
| [St Albans Church Copenhagen 2019 Copenhagen.jpg](https://commons.wikimedia.org/wiki/File:St_Albans_Church_Copenhagen_2019_Copenhagen.jpg) | **6.39** | 6.59 | 6.52 | 6.52 | 7.00 | 6.52 | 7.11 | 6.72 | 7.93 | 8.66 | 12.67 |
| [St Albans, Golders Green-1.jpg](https://commons.wikimedia.org/wiki/File:St_Albans,_Golders_Green-1.jpg) | **6.30** | 6.71 | 6.58 | 6.68 | 6.66 | 6.66 | 6.78 | 6.92 | 7.78 | 7.33 | 13.18 |
| [St. Alexis Cathedral, Samarkand 01.jpg](https://commons.wikimedia.org/wiki/File:St._Alexis_Cathedral,_Samarkand_01.jpg) | 5.16 | 5.17 | **5.11** | 5.24 | 5.20 | 5.15 | 6.15 | 5.84 | 6.44 | 6.38 | 16.18 |
| [Statues of Urbino Cathedral.jpg](https://commons.wikimedia.org/wiki/File:Statues_of_Urbino_Cathedral.jpg) | 4.31 | **4.30** | 4.93 | 4.31 | 4.32 | 4.33 | 4.78 | 4.46 | 6.27 | 7.18 | 10.04 |
| [The Triumphal Procession Carrying the Spoils from ](https://commons.wikimedia.org/wiki/File:The_Triumphal_Procession_Carrying_the_Spoils_from_the_Temple_of_Jerusalem,_attributed_to_Jean-Guillaume_Moitte,_c._1797,_terracotta_-_Fogg_Art_Museum,_Harvard_University_-_DSC01402.jpg) | 4.41 | 4.40 | **4.15** | 4.37 | 4.27 | 4.18 | 4.76 | 4.22 | 4.42 | 6.66 | 8.84 |
| [Tombs at Chor-Bakr Mausoleum 01.jpg](https://commons.wikimedia.org/wiki/File:Tombs_at_Chor-Bakr_Mausoleum_01.jpg) | 4.47 | 4.49 | 4.47 | **4.47** | 4.55 | 4.61 | 5.56 | 5.21 | 6.36 | 8.88 | 11.40 |
| [View of La Thuile from the Bosco Express chairlift](https://commons.wikimedia.org/wiki/File:View_of_La_Thuile_from_the_Bosco_Express_chairlift,_2024.jpg) | **5.95** | 5.98 | 6.17 | 6.17 | 6.65 | 6.64 | 7.12 | 7.00 | 7.14 | 7.71 | 16.03 |
| [Vincent Van Gogh.- Vue d'Arles.jpg](https://commons.wikimedia.org/wiki/File:Vincent_Van_Gogh.-_Vue_d%27Arles.jpg) | 9.55 | 9.55 | 10.38 | 10.37 | 10.63 | **9.49** | 11.24 | 10.42 | 10.43 | 10.89 | 19.58 |
| [Vue depuis la terrasse du Palais Idéal en mai 2014](https://commons.wikimedia.org/wiki/File:Vue_depuis_la_terrasse_du_Palais_Id%C3%A9al_en_mai_2014.jpg) | 6.50 | **6.40** | 6.60 | 6.75 | 6.92 | 6.50 | 6.75 | 6.86 | 9.20 | 7.93 | 15.78 |
| [Waxing moon in trees.jpg](https://commons.wikimedia.org/wiki/File:Waxing_moon_in_trees.jpg) | 4.02 | 4.11 | 4.00 | 3.99 | **3.95** | 4.02 | 4.45 | 4.35 | 4.19 | 4.98 | 8.71 |
| [White-browed sparrow-weaver (Plocepasser mahali).j](https://commons.wikimedia.org/wiki/File:White-browed_sparrow-weaver_(Plocepasser_mahali).jpg) | 5.91 | 6.12 | 6.00 | 6.13 | 6.26 | **5.87** | 6.36 | 6.06 | 6.33 | 7.03 | 12.36 |
| [Wirbler und Staubsack.JPG](https://commons.wikimedia.org/wiki/File:Wirbler_und_Staubsack.JPG) | 3.24 | 3.24 | 3.19 | 3.21 | 3.23 | **3.16** | 3.72 | 3.23 | 3.49 | 5.72 | 7.55 |
| [Xantho poressa 2009 G4.jpg](https://commons.wikimedia.org/wiki/File:Xantho_poressa_2009_G4.jpg) | 7.23 | **7.23** | 7.42 | 7.42 | 7.26 | 7.44 | 8.19 | 7.98 | 8.09 | 9.16 | 13.44 |
| [Зеленоград 2026, префектура (бывш. горсовет) 02.jp](https://commons.wikimedia.org/wiki/File:%D0%97%D0%B5%D0%BB%D0%B5%D0%BD%D0%BE%D0%B3%D1%80%D0%B0%D0%B4_2026,_%D0%BF%D1%80%D0%B5%D1%84%D0%B5%D0%BA%D1%82%D1%83%D1%80%D0%B0_(%D0%B1%D1%8B%D0%B2%D1%88._%D0%B3%D0%BE%D1%80%D1%81%D0%BE%D0%B2%D0%B5%D1%82)_02.jpg) | 5.00 | 5.14 | **4.84** | 4.85 | 5.16 | 4.98 | 5.52 | 5.54 | 6.86 | 6.13 | 12.33 |
| [Речная церковь.jpg](https://commons.wikimedia.org/wiki/File:%D0%A0%D0%B5%D1%87%D0%BD%D0%B0%D1%8F_%D1%86%D0%B5%D1%80%D0%BA%D0%BE%D0%B2%D1%8C.jpg) | **6.34** | 7.28 | 6.43 | 6.43 | 7.03 | 7.33 | 7.76 | 7.33 | 8.83 | 9.72 | 12.27 |
| [Челябинск 2026. Трактор С-60.jpg](https://commons.wikimedia.org/wiki/File:%D0%A7%D0%B5%D0%BB%D1%8F%D0%B1%D0%B8%D0%BD%D1%81%D0%BA_2026._%D0%A2%D1%80%D0%B0%D0%BA%D1%82%D0%BE%D1%80_%D0%A1-60.jpg) | **4.65** | 4.80 | 4.66 | 4.66 | 4.69 | 4.72 | 5.02 | 5.04 | 5.14 | 5.50 | 10.74 |

## Recolouring

100 pairs of photos drawn at random (seed 0): the target is repainted in the source's colours. Three things matter, and they pull against each other:

- **Colour distance to the source** (lower is better): how far the result's colours are from the source photo's, as the sliced Wasserstein distance between their Lab colour distributions.
- **Structure kept** (higher is better): SSIM between the result's lightness and the original's, in 7 × 7 windows. 1.0 means the shading and edges are untouched.
- **Edges kept** (higher is better): correlation between the gradient magnitudes of the result's lightness and the original's.
- **Grain**: fine detail in the result's lightness as a multiple of the original's (1.0 = unchanged).

Every method can be dialled back (Palette Thief with `strength` or `lightness`, the others by mixing their result with the original), so compare methods at similar structure, not only at full strength.

| Method | Colour distance to the source ↓ | Structure kept (SSIM) ↑ | Edges kept ↑ | Grain | Time per photo |
| --- | --- | --- | --- | --- | --- |
| (photo left as it is) | 13.9 ± 1.0 | 1.000 | 1.000 | 1.00× | |
| **Palette Thief (optimal transport)** | 6.0 ± 0.5 | 0.951 ± 0.010 | 0.988 ± 0.002 | 0.94× | 14.02 s |
| Palette Thief, lightness followed fully | 3.9 ± 0.3 | 0.852 ± 0.024 | 0.941 ± 0.012 | 0.89× | 0.43 s |
| Palette Thief, lightness kept | 9.2 ± 0.8 | 1.000 ± 0.000 | 1.000 ± 0.000 | 1.00× | 0.41 s |
| Palette Thief at strength 0.5 | 9.3 ± 0.6 | 0.982 ± 0.005 | 0.997 ± 0.001 | 0.97× | 0.43 s |
| Palette Thief, not smoothed | 5.8 ± 0.5 | 0.933 ± 0.012 | 0.965 ± 0.006 | 0.97× | 0.20 s |
| Palette Thief 0.1 (pairing by lightness rank) | 7.8 ± 0.8 | 0.932 ± 0.012 | 0.976 ± 0.005 | 0.99× | 0.42 s |
| Reinhard colour transfer | 5.5 ± 0.4 | 0.872 ± 0.022 | 0.979 ± 0.008 | 0.97× | 0.10 s |
| Reinhard at 50% | 8.7 ± 0.5 | 0.956 ± 0.010 | 0.994 ± 0.002 | 0.98× | 0.17 s |
| Lab histogram matching | 2.9 ± 0.3 | 0.731 ± 0.032 | 0.774 ± 0.032 | 1.23× | 0.23 s |
| Lab histogram matching at 50% | 7.7 ± 0.5 | 0.902 ± 0.014 | 0.933 ± 0.011 | 1.05× | 0.33 s |
| Monge-Kantorovich linear (Pitié 2007) | 4.8 ± 0.4 | 0.861 ± 0.022 | 0.967 ± 0.008 | 1.00× | 0.11 s |
| Monge-Kantorovich linear at 50% | 8.4 ± 0.5 | 0.952 ± 0.010 | 0.990 ± 0.003 | 0.99× | 0.23 s |
| Iterative distribution transfer (Pitié 2005) | 0.7 ± 0.4 | 0.622 ± 0.032 | 0.665 ± 0.036 | 1.45× | 1.30 s |
| Iterative distribution transfer at 50% | 7.1 ± 0.6 | 0.839 ± 0.017 | 0.883 ± 0.019 | 1.12× | 1.33 s |

### Ablation

Each row switches off one part of the default and reports the change in each score, averaged over the same pairs, with a 95% bootstrap interval; (n.s.) marks a change smaller than its interval.

| Change from the default | Colour distance ↓ | Structure kept (SSIM) ↑ | Edges kept ↑ | Grain |
| --- | --- | --- | --- | --- |
| optimal transport → pairing by lightness rank | +2.85 ± 0.50 | +0.026 ± 0.007 | +0.006 ± 0.002 | +0.05× ± 0.01 |
| guided-filter smoothing → none | -0.18 ± 0.05 | -0.018 ± 0.003 | -0.023 ± 0.004 | +0.03× ± 0.01 |
| gamut mapping → clipping | +0.00 ± 0.00 (n.s.) | +0.000 ± 0.000 (n.s.) | -0.000 ± 0.000 | -0.00× ± 0.00 |
| lightness 0.5 → 1 (follow the palette fully) | -2.05 ± 0.32 | -0.098 ± 0.016 | -0.047 ± 0.009 | -0.05× ± 0.02 |
| lightness 0.5 → 0 (keep the target's) | +3.20 ± 0.40 | +0.049 ± 0.010 | +0.012 ± 0.002 | +0.06× ± 0.02 |

## Speed and memory

The astronaut photo from scikit-image resized to each size; one run each, 6 colours. Memory is the peak that Python's tracemalloc sees on top of the input image, so it includes the result (a 12 MP picture is 269 MiB as float64 RGB). Python 3.14.5, NumPy 2.5.5, Pillow 13.0.0, scikit-learn 1.10.0, colorthief 0.2.1, on Windows with an AMD Ryzen 7 5825U with Radeon Graphics.

| Image | `palette` | `posterise` | `transfer` |
| --- | --- | --- | --- |
| 600 × 400 (0.25 MP) | 0.06 s, 2 MiB | 0.03 s, 17 MiB | 0.21 s, 36 MiB |
| 1200 × 800 (1 MP) | 0.05 s, 2 MiB | 0.12 s, 29 MiB | 0.46 s, 69 MiB |
| 2400 × 1600 (4 MP) | 0.03 s, 2 MiB | 0.54 s, 117 MiB | 1.38 s, 158 MiB |
| 4200 × 2800 (12 MP) | 0.09 s, 2 MiB | 1.65 s, 359 MiB | 3.52 s, 376 MiB |
