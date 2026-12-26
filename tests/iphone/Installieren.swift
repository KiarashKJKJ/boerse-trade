import XCTest

/// Macht im iPhone-Simulator genau das, was du auf dem Handy machst: Seite in Safari öffnen, zum Home-Bildschirm
/// hinzufügen, öffnen, Mitteilungen erlauben, etwas fragen, einen eigenen Kauf eintragen. Der Code steckt im Link und soll von selbst
/// mitkommen. Dazu das Gleiche auf einem Handy, das die App mit altem Symbol schon hat. Von jedem Schritt gibt es ein Bild.
final class Installieren: XCTestCase {
    let umgebung = ProcessInfo.processInfo.environment
    let safari = XCUIApplication(bundleIdentifier: "com.apple.mobilesafari")
    let system = XCUIApplication(bundleIdentifier: "com.apple.springboard")
    /// Das Teilen-Menü gehört einem anderen Programm. Seine Stellen zählen ab dem oberen Rand des Menüs, nicht des
    /// Bildschirms. Ganz aufgezogen liegt es direkt unter der Statusleiste.
    let menueOben: CGFloat = 62
    /// Der Bildschirm in echt. UIScreen.main ist im Testprogramm nur 320 × 480 groß.
    lazy var bild: CGRect = (try? system.snapshot().frame) ?? CGRect(x: 0, y: 0, width: 440, height: 956)
    var nr = 20

    struct Fund { let name: String; let mitte: CGPoint; let aktiv: Bool }

    /// Etwas vom Programm auf dem Mac erledigen lassen (app_iphone.py): Es findet die Datei und löscht sie, wenn es fertig ist.
    func bitte(_ datei: String, _ inhalt: String = "") {
        let ort = URL(fileURLWithPath: umgebung["BILDER"]!).appendingPathComponent(datei)
        try? Data(inhalt.utf8).write(to: ort, options: .atomic)
        let ende = Date().addingTimeInterval(70)
        while FileManager.default.fileExists(atPath: ort.path), Date() < ende { warte(0.3) }
    }

    /// Auch das Bild macht der Mac: Ist der Simulator gerade zu langsam für ein Bild, würde der Test sonst abbrechen.
    func foto(_ name: String) {
        nr += 1
        bitte("\(nr)_\(name).bitte")
    }

    func warte(_ sekunden: TimeInterval) { Thread.sleep(forTimeInterval: sekunden) }

    /// Ein einziger Schnappschuss je Versuch. Safari ist im Simulator oft lange beschäftigt, und eine normale
    /// Rückfrage („exists“, „isHittable“, „tap“) würde dann den ganzen Test abbrechen.
    func finde(_ namen: [String], in app: XCUIApplication, frist: TimeInterval = 20) -> Fund? {
        let ende = Date().addingTimeInterval(frist)
        let wahl = NSCompoundPredicate(orPredicateWithSubpredicates: namen.map { NSPredicate(format: "label ==[c] %@ OR identifier ==[c] %@", $0, $0) })
        repeat {
            if let s = try? app.descendants(matching: .any).matching(wahl).firstMatch.snapshot(), s.frame.width > 0 {
                return Fund(name: s.label, mitte: CGPoint(x: s.frame.midX, y: s.frame.midY), aktiv: s.isEnabled)
            }
            warte(1)
        } while Date() < ende
        return nil
    }

    /// Über die Stelle auf dem Bildschirm antippen, ausgehend vom Home-Bildschirm: Das wartet nicht auf Safari.
    func antippen(_ stelle: CGPoint) {
        system.coordinate(withNormalizedOffset: .zero).withOffset(CGVector(dx: stelle.x, dy: stelle.y)).tap()
    }

    func wischeHoch() {
        system.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.82))
            .press(forDuration: 0.05, thenDragTo: system.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.35)))
    }

    /// Antippen. Ist der Knopf nicht da, wird gezeigt, was es stattdessen gibt.
    func tippe(_ namen: String..., in app: XCUIApplication, schritt: String, frist: TimeInterval = 40) -> Bool {
        if let fund = finde(namen, in: app, frist: frist) {
            antippen(fund.mitte)
            print("SCHRITT ✅ \(schritt): „\(fund.name)“ bei \(Int(fund.mitte.x)), \(Int(fund.mitte.y))")
            return true
        }
        print("SCHRITT ❌ \(schritt): nicht gefunden. Zu sehen ist:\n\(app.debugDescription)")
        foto("fehlt_\(schritt)")
        return false
    }

    func fehlt(_ was: String) -> Bool {
        XCTFail(was)
        return false
    }

    // MARK: Auf den Home-Bildschirm

    func oeffneLink() {
        XCUIDevice.shared.system.open(URL(string: umgebung["ADRESSE"]!)!)
        XCTAssertNotNil(finde(["Hol dir die App"], in: safari, frist: 180), "Seite nicht geladen")
        warte(25)   // bis die Seite ganz fertig ist, sonst geht das Menü wieder zu
        if let hinweis = finde(["Schließen", "Close"], in: safari, frist: 3) { antippen(hinweis.mitte) }
        warte(2)
        foto("safari")
    }

    /// Alle Knöpfe eines Programms, so wie sie gerade dastehen.
    func knoepfe(in app: XCUIApplication) -> [XCUIElementSnapshot] {
        func sammle(_ s: XCUIElementSnapshot) -> [XCUIElementSnapshot] { (s.elementType == .button ? [s] : []) + s.children.flatMap(sammle) }
        guard let alles = try? app.snapshot() else { return [] }
        return sammle(alles)
    }

    /// Das Menü mit „Teilen“: bis iOS 26 die drei Punkte rechts unten, seit iOS 27 die drei Striche links in der Adressleiste.
    /// Ist beides nicht zu finden, hilft langes Drücken auf die Adresse.
    func menueOeffnen() {
        let ende = Date().addingTimeInterval(40)
        var unten: [XCUIElementSnapshot] = []
        repeat {
            unten = knoepfe(in: safari).filter { $0.frame.midY > bild.height * 0.8 && $0.frame.width > 0 }
            let punkte = unten.first { $0.identifier == "MoreMenuButton" || ["Weitere", "More"].contains($0.label) }
            let striche = unten.first { ($0.label + $0.identifier).range(of: "men[uü]", options: [.regularExpression, .caseInsensitive]) != nil }
            if let knopf = punkte ?? striche {
                antippen(CGPoint(x: knopf.frame.midX, y: knopf.frame.midY))
                print("SCHRITT ✅ Menü von Safari: „\(knopf.label)“ (\(knopf.identifier)) bei \(Int(knopf.frame.midX)), \(Int(knopf.frame.midY))")
                return
            }
            warte(1)
        } while Date() < ende
        let da = unten.map { "„\($0.label)“ (\($0.identifier)) bei \(Int($0.frame.midX)), \(Int($0.frame.midY))" }
        print("SCHRITT … Menü von Safari nicht gefunden, unten steht nur: \(da.joined(separator: ", ")). Langes Drücken auf die Adresse")
        system.coordinate(withNormalizedOffset: .zero).withOffset(CGVector(dx: bild.midX, dy: bild.height - 58)).press(forDuration: 1.2)
    }

    /// „Zum Home-Bildschirm“ im Teilen-Menü. Dafür wird das Menü aufgezogen und weitergeschoben. Hilft das nicht, wird „Mehr anzeigen“ angetippt.
    func eintrag() -> Fund? {
        for versuch in 1...5 {
            wischeHoch()
            warte(6)
            if let fund = finde(["Zum Home-Bildschirm", "Add to Home Screen"], in: safari, frist: 15) {
                if fund.mitte.y + menueOben < bild.height - 40 { return fund }   // sonst steht es noch unter dem Rand
            } else if versuch > 2, let mehr = finde(["Mehr anzeigen", "View More"], in: safari, frist: 1) {
                antippen(CGPoint(x: mehr.mitte.x, y: mehr.mitte.y + menueOben))
                print("SCHRITT … „\(mehr.name)“ angetippt")
                warte(4)
            }
        }
        return nil
    }

    /// „Hinzufügen“ antippen, bis es weg ist. Solange iOS Namen und Symbol noch lädt, ist der Knopf grau und tut nichts.
    /// Auch hier ist nicht sicher, ab wo die Stellen zählen: erst wie angegeben tippen, und wenn der Knopf danach noch da ist, tiefer.
    func fuegeHinzu() -> Bool {
        let ende = Date().addingTimeInterval(360)
        var getippt = 0
        while Date() < ende, getippt < 6 {
            guard let knopf = finde(["Hinzufügen", "Add"], in: safari, frist: getippt == 0 ? 60 : 12) else {
                if getippt > 0 { return true }
                break
            }
            if knopf.aktiv {
                let y = knopf.mitte.y + (getippt % 2 == 0 ? 0 : menueOben)
                antippen(CGPoint(x: knopf.mitte.x, y: y))
                print("SCHRITT ✅ „\(knopf.name)“ angetippt bei \(Int(knopf.mitte.x)), \(Int(y))")
                getippt += 1
                warte(8)
            }
            warte(2)
        }
        print("SCHRITT ❌ Hinzufügen: \(getippt)-mal angetippt, fertig ist es nicht. Zu sehen ist:\n\(safari.debugDescription)")
        foto("fehlt_hinzufuegen")
        return false
    }

    /// Das Teilen-Menü öffnen, ganz aufziehen und den Eintrag „Zum Home-Bildschirm“ suchen.
    func teilenMenue() -> Fund? {
        if finde(["Teilen", "ShareButton"], in: safari, frist: 2) == nil {
            menueOeffnen()
            warte(4)
            foto("menue")
        }
        guard tippe("Teilen", "ShareButton", "Share", in: safari, schritt: "Teilen") else { return nil }
        // Das Teilen-Menü lädt im Simulator sehr lange. Erst wenn es da ist, lässt es sich ganz nach oben ziehen.
        _ = finde(["Kopieren", "Copy"], in: safari, frist: 240)
        warte(8)
        foto("teilen")
        let gefunden = eintrag()
        foto("teilen_ganz")
        return gefunden
    }

    /// In Safari: Teilen, „Zum Home-Bildschirm“, „Hinzufügen“. Danach ist der Home-Bildschirm zu sehen.
    func zumHomeBildschirm() -> Bool {
        var gefunden = teilenMenue()
        for _ in 1...2 where gefunden == nil {
            print("SCHRITT … Im Teilen-Menü nichts gefunden. Safari noch einmal neu öffnen")
            safari.terminate()
            oeffneLink()
            gefunden = teilenMenue()
        }
        guard let ziel = gefunden else {
            print("SCHRITT ❌ Zum Home-Bildschirm: nicht gefunden. Zu sehen ist:\n\(safari.debugDescription)")
            return fehlt("Zum Home-Bildschirm")
        }
        for versatz in [menueOben, 0] {
            antippen(CGPoint(x: ziel.mitte.x, y: ziel.mitte.y + versatz))
            print("SCHRITT ✅ „\(ziel.name)“ angetippt bei \(Int(ziel.mitte.x)), \(Int(ziel.mitte.y + versatz))")
            warte(25)
            if finde(["Hinzufügen", "Add"], in: safari, frist: 45) != nil { break }
        }
        foto("hinzufuegen")
        guard fuegeHinzu() else { return fehlt("Hinzufügen") }
        warte(5)
        foto("home")
        return true
    }

    /// Wo die Symbole der App auf dem Home-Bildschirm liegen. Wartet etwas, bis es so viele sind.
    func symbole(_ anzahl: Int) -> [CGPoint] {
        let ende = Date().addingTimeInterval(45)
        var da: [CGPoint] = []
        repeat {
            da = system.icons.matching(NSPredicate(format: "label ==[c] %@", "Signale")).allElementsBoundByIndex
                .compactMap { try? $0.snapshot().frame }.filter { $0.width > 0 }.map { CGPoint(x: $0.midX, y: $0.midY) }
            if da.count == anzahl { break }
            warte(2)
        } while Date() < ende
        return da
    }

    /// Womit beginnt die App? „Passt!“ heißt: noch leer, aber den Code kennt sie schon. „Stand jetzt“ heißt: fertig eingerichtet.
    func beginnt(_ app: XCUIApplication, mit soll: String, _ was: String) {
        let da = (finde([soll], in: app, frist: 90) ?? finde(["Passt!", "Willkommen!", "Stand jetzt"], in: app, frist: 5))?.name ?? "nichts davon"
        print("SCHRITT \(da == soll ? "✅" : "❌") \(was): „\(da)“")
        XCTAssertEqual(da, soll, was)
    }

    // MARK: „Dein Schein“ mit Fingertipps, Tastatur und Zwischenablage

    /// Ein Textfeld der App, so wie es gerade dasteht.
    func feld(_ name: String, in app: XCUIApplication, frist: TimeInterval = 20) -> XCUIElementSnapshot? {
        let ende = Date().addingTimeInterval(frist)
        let wahl = NSPredicate(format: "label ==[c] %@", name)
        repeat {
            if let s = try? app.textFields.matching(wahl).firstMatch.snapshot(), s.frame.width > 0 { return s }
            warte(1)
        } while Date() < ende
        return nil
    }

    /// Steht das im Feld? Manches kommt erst nach ein paar Sekunden.
    func erwarte(_ soll: String, inFeld name: String, app: XCUIApplication, frist: TimeInterval = 40) {
        let ende = Date().addingTimeInterval(frist)
        var da = "(Feld fehlt)"
        repeat {
            if let s = feld(name, in: app, frist: 3) { da = (s.value as? String) ?? "" }
            if da == soll { break }
            warte(1)
        } while Date() < ende
        print("SCHRITT \(da == soll ? "✅" : "❌") \(name): „\(da)“, erwartet „\(soll)“")
        if da != soll { XCTFail(name) }
    }

    /// Die Seite so weit hochschieben (unter null: herunter). Am Ende hält der Finger still, sonst rollt sie noch weiter.
    func schiebe(um weg: CGFloat) {
        let mitte = bild.height * 0.37, halb = max(-150, min(150, weg / 2)), null = system.coordinate(withNormalizedOffset: .zero)
        let von = null.withOffset(CGVector(dx: bild.midX, dy: mitte + halb)), nach = null.withOffset(CGVector(dx: bild.midX, dy: mitte - halb))
        von.press(forDuration: 0.05, thenDragTo: nach, withVelocity: .default, thenHoldForDuration: 0.5)
    }

    /// Nötigenfalls erst hinschieben: Die Stelle soll nicht unter der Kopfzeile liegen und nicht hinter der Tastatur.
    func insBild(_ suche: () -> CGPoint?) -> CGPoint? {
        let oben = bild.height * 0.17, unten = bild.height * 0.55
        var weg: [Int] = []
        defer { if weg.count > 1 { print("SCHRITT … hingeschoben: \(weg.map(String.init).joined(separator: " → "))") } }
        while let p = suche() {
            weg.append(Int(p.y))
            if (p.y > oben && p.y < unten) || weg.count > 6 { return p }   // gemessen wird immer nach dem letzten Schieben
            schiebe(um: p.y - (oben + unten) / 2)
            warte(2)
        }
        return nil
    }

    /// Ist die Tastatur da?
    func tastatur(in app: XCUIApplication, frist: TimeInterval = 8) -> Bool {
        let ende = Date().addingTimeInterval(frist)
        repeat {
            if let s = try? app.keyboards.firstMatch.snapshot(), s.frame.height > 0 { return true }
            warte(1)
        } while Date() < ende
        return false
    }

    func tippeImBild(_ name: String, in app: XCUIApplication, schritt: String) -> Bool {
        guard let stelle = insBild({ self.finde([name], in: app, frist: 40)?.mitte }) else {
            print("SCHRITT ❌ \(schritt): nicht gefunden. Zu sehen ist:\n\(app.debugDescription)")
            foto("fehlt_\(schritt)")
            XCTFail(schritt)
            return false
        }
        antippen(stelle)
        print("SCHRITT ✅ \(schritt) angetippt bei \(Int(stelle.x)), \(Int(stelle.y))")
        return true
    }

    /// Ins Feld tippen, mit der Tastatur schreiben und nachsehen, was danach wirklich darin steht.
    func schreibe(_ text: String, inFeld name: String, app: XCUIApplication, erwartet: String) {
        for versuch in 1...3 {
            guard let stelle = insBild({ self.feld(name, in: app).map { CGPoint(x: $0.frame.midX, y: $0.frame.midY) } }) else {
                print("SCHRITT ❌ Feld „\(name)“ nicht gefunden. Zu sehen ist:\n\(app.debugDescription)")
                return XCTFail(name)
            }
            antippen(stelle)
            if tastatur(in: app) { break }   // Ohne sie bricht typeText den ganzen Test ab
            print("SCHRITT ❌ \(name): keine Tastatur nach dem \(versuch). Tipp bei \(Int(stelle.x)), \(Int(stelle.y))")
            XCTFail("\(name): keine Tastatur")
            foto("keine_tastatur_\(versuch)")
            if versuch == 3 { return }
        }
        warte(2)
        app.typeText(text)
        warte(2)
        erwarte(erwartet, inFeld: name, app: app)
    }

    /// ISIN einfügen, Einsatz tippen, eintragen, wieder austragen. Scheine und Kurse sind ausgedacht (siehe app_umgebung.py).
    func eigenerKauf(in app: XCUIApplication) {
        let isin = "ISIN aus Trade Republic", long = "DE000TEST017", zeile = NSPredicate(format: "label CONTAINS[c] %@", "Nvidia")
        guard let nvidia = try? app.links.matching(zeile).firstMatch.snapshot() else {
            print("SCHRITT ❌ Nvidia: nicht gefunden. Zu sehen ist:\n\(app.debugDescription)")
            return XCTFail("Nvidia")
        }
        antippen(CGPoint(x: nvidia.frame.midX, y: nvidia.frame.midY))
        warte(8)
        foto("aktie")
        bitte("zwischenablage.kopieren", long)   // als hättest du sie in Trade Republic kopiert
        guard tippeImBild("Einfügen", in: app, schritt: "Einfügen") else { return }
        warte(3)
        foto("schein_einfuegen")
        _ = tippe("Einsetzen", "Paste", in: app, schritt: "Einsetzen", frist: 10)   // iOS fragt nach
        erwarte(long, inFeld: isin, app: app)
        if (feld(isin, in: app, frist: 3)?.value as? String) != long {   // damit die nächsten Schritte trotzdem etwas zeigen
            schreibe(String(repeating: XCUIKeyboardKey.delete.rawValue, count: 40) + long + "\n", inFeld: isin, app: app, erwartet: long)
        }
        for _ in 1...3 where feld("Knock-out ($)", in: app, frist: 25) == nil {   // ist der Mac überlastet, kommt die Antwort zu spät, und die App bietet das an
            if tippe("Noch einmal suchen", in: app, schritt: "Noch einmal suchen", frist: 3) { warte(5) }
        }
        erwarte("138,87", inFeld: "Knock-out ($)", app: app)
        erwarte("50", inFeld: "Hebel (ungefähr)", app: app)
        foto("schein_gefunden")
        schreibe("20", inFeld: "Einsatz (€)", app: app, erwartet: "20")   // ersetzt, was schon dasteht
        foto("schein_einsatz")
        guard tippeImBild("Ich bin drin", in: app, schritt: "Ich bin drin") else { return }
        let drin = finde(["Bin raus"], in: app, frist: 60) != nil
        print("SCHRITT \(drin ? "✅" : "❌") Kauf eingetragen")
        if !drin { XCTFail("Kauf nicht eingetragen") }
        warte(2)
        foto("schein_drin")
        guard tippeImBild("Bin raus", in: app, schritt: "Bin raus") else { return }
        let weg = finde(["Dein Schein"], in: app, frist: 60) != nil
        print("SCHRITT \(weg ? "✅" : "❌") Kauf wieder ausgetragen")
        if !weg { XCTFail("Kauf nicht ausgetragen") }
        warte(3)
        let danach = feld(isin, in: app).map { Int($0.frame.midY) } ?? 0, sichtbar = danach > 130   // so weit reicht die Kopfzeile
        print("SCHRITT \(sichtbar ? "✅" : "❌") Das ISIN-Feld steht danach im Bild: \(danach)")
        if !sichtbar { XCTFail("ISIN-Feld verdeckt") }
        foto("schein_danach")
        schreibe("DE000TEST025\n", inFeld: isin, app: app, erwartet: "DE000TEST025")   // diesmal getippt, die Eingabetaste schließt die Tastatur
        erwarte("144,53", inFeld: "Knock-out ($)", app: app)
        foto("schein_getippt")
        _ = tippeImBild("Nvidia im Fokus", in: app, schritt: "Stern")
        warte(3)
        foto("stern")
    }

    /// „Frag die App“ mit der echten Tastatur: Sie darf das Feld nicht verdecken, und wenn sie weg ist, muss alles wieder an seinem Platz sein.
    func fragDieApp(in app: XCUIApplication) {
        guard tippe("Frag die App …", "Frag die App", in: app, schritt: "Frag die App") else { return XCTFail("Frag die App") }
        let da = tastatur(in: app, frist: 20)
        warte(2)
        foto("frage_tastatur")
        guard da, let f = feld("Deine Frage", in: app)?.frame else {
            print("SCHRITT ❌ Fragefeld oder Tastatur fehlt. Zu sehen ist:\n\(app.debugDescription)")
            XCTFail("Fragefeld")
            _ = tippe("Schließen", in: app, schritt: "Frage schließen", frist: 5)   // die übrigen Schritte sollen trotzdem etwas zeigen
            return
        }
        let tasten: CGFloat = (try? app.keyboards.firstMatch.snapshot())?.frame.minY ?? 0
        let frei = f.minY > menueOben && f.maxY < tasten
        print("SCHRITT \(frei ? "✅" : "❌") Das Fragefeld steht frei: \(Int(f.minY)) bis \(Int(f.maxY)), die Tastatur beginnt bei \(Int(tasten))")
        if !frei { XCTFail("Fragefeld verdeckt") }
        app.typeText("wann macht die börse auf\n")
        let antwort = app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH %@", "Die US-Börse"))
        let ende = Date().addingTimeInterval(20)
        var stelle = CGRect.zero   // null: Sie ist nicht da
        repeat {
            warte(1)
            stelle = (try? antwort.firstMatch.snapshot())?.frame ?? .zero
        } while stelle.height == 0 && Date() < ende
        warte(1)
        foto("frage_antwort")
        let zu = !tastatur(in: app, frist: 1)
        let sichtbar = stelle.minY > menueOben && stelle.maxY < bild.height * 0.8
        print("SCHRITT \(zu && sichtbar ? "✅" : "❌") Die Antwort ist zu sehen: \(Int(stelle.minY)) bis \(Int(stelle.maxY)), Tastatur \(zu ? "zu" : "noch da")")
        if !zu || !sichtbar { XCTFail("Antwort nicht zu sehen") }
        guard tippe("Schließen", in: app, schritt: "Frage schließen") else { return XCTFail("Schließen") }
        warte(2)
        let unten: CGFloat = finde(["Mehr"], in: app)?.mitte.y ?? 0
        let richtig = unten > bild.height * 0.85
        print("SCHRITT \(richtig ? "✅" : "❌") Danach sitzt die Leiste wieder ganz unten: \(Int(unten)) von \(Int(bild.height))")
        if !richtig { XCTFail("Leiste verrutscht") }
        foto("frage_zu")
    }

    /// Kam die Frage von iOS nicht? Dann rät die App, sie ganz zu schließen und neu zu öffnen. Hilft das?
    func nochEinmalFragen(in app: XCUIApplication) -> Bool {
        app.terminate()
        warte(3)
        guard tippe("Signale", in: system, schritt: "App neu öffnen"),
              tippe("Mitteilungen einschalten", in: app, schritt: "Karte auf der Startseite", frist: 90) else { return false }
        warte(4)
        guard tippe("Mitteilungen erlauben", "Noch einmal versuchen", in: app, schritt: "Mitteilungen noch einmal erlauben") else { return false }
        warte(5)
        foto("frage_neu")
        return tippe("Erlauben", "Allow", in: system, schritt: "Erlauben nach dem Neustart der App", frist: 90)
    }

    func testAufDenHomeBildschirm() throws {
        continueAfterFailure = true
        oeffneLink()
        _ = tippe("Code kopieren, falls die App danach fragt", in: safari, schritt: "Zur Sicherheit kopieren", frist: 10)
        warte(4)
        guard zumHomeBildschirm() else { return }
        guard tippe("Signale", in: system, schritt: "Neues Symbol öffnen") else { return XCTFail("Symbol fehlt") }
        warte(20)
        foto("app_geoeffnet")
        let app = XCUIApplication(bundleIdentifier: "com.apple.webapp")
        if finde(["Passt!", "Willkommen!"], in: app, frist: 90)?.name == "Passt!" {
            print("SCHRITT ✅ Der Code kam von selbst mit")
        } else {
            print("SCHRITT ❌ Der Code kam nicht mit. Zu sehen ist:\n\(app.debugDescription)")
            XCTFail("Code kam nicht mit")
            _ = tippe("Kopierten Code einfügen", in: app, schritt: "Kopierten Code einfügen")
            warte(3)
            foto("einfuegen")
            _ = tippe("Einsetzen", "Paste", in: app, schritt: "Einsetzen", frist: 10)   // iOS fragt nach
            if finde(["Passt!"], in: app, frist: 40) != nil {
                print("SCHRITT ✅ Kopierter Code angenommen")
            } else {
                print("SCHRITT ❌ Einfügen hat nicht geklappt")
                foto("nicht_eingefuegt")
                let feld = app.textFields.firstMatch
                guard feld.waitForExistence(timeout: 10) else { return XCTFail("Code-Feld") }
                feld.tap()
                feld.typeText(umgebung["CODE"]! + "\n")   // die Pfeil-Taste schickt ab. „Weiter“ rutscht mit der Tastatur an eine andere Stelle
                foto("code")
                guard finde(["Passt!"], in: app, frist: 90) != nil else { foto("code_falsch"); return XCTFail("Code nicht angenommen") }
            }
        }
        foto("passt")
        guard tippe("Mitteilungen erlauben", in: app, schritt: "Mitteilungen erlauben") else { return XCTFail("Mitteilungen") }
        warte(5)
        foto("frage")
        if !tippe("Erlauben", "Allow", in: system, schritt: "Erlauben", frist: 120) {
            XCTFail("iOS hat nicht gefragt")
            if !nochEinmalFragen(in: app) { _ = tippe("Zur App", "Später", in: app, schritt: "Ohne Mitteilungen weiter") }   // die übrigen Schritte sollen trotzdem etwas zeigen
        }
        warte(12)
        foto("danach")
        XCTAssertNotNil(finde(["Stand jetzt"], in: app, frist: 40), "Startseite")
        warte(3)
        foto("start")
        fragDieApp(in: app)
        wischeHoch()
        warte(3)
        foto("start_unten")
        antippen(CGPoint(x: bild.midX, y: bild.height * 0.21))
        warte(4)
        foto("meldung_offen")   // muss oben beginnen
        _ = tippe("Zurück", in: app, schritt: "Zurück")
        warte(3)
        foto("zurueck")         // wieder an derselben Stelle
        _ = tippe("Aktien", in: app, schritt: "Aktien")
        warte(3)
        foto("aktien")
        eigenerKauf(in: app)
        _ = tippe("Mehr", in: app, schritt: "Mehr")
        warte(3)
        foto("mehr")
        XCUIDevice.shared.press(.home)
        warte(3)
        foto("ende")
    }

    /// Die frisch geöffnete App einrichten, samt Mitteilungen. Fragt iOS nicht, bietet die App es noch einmal an.
    func richteEin(_ app: XCUIApplication, _ welche: String) {
        var gefragt = false
        for versuch in 1...3 where !gefragt {
            guard tippe("Mitteilungen erlauben", in: app, schritt: "\(welche): „Mitteilungen erlauben“ (\(versuch). Mal)", frist: 120) else { break }
            gefragt = tippe("Erlauben", "Allow", in: system, schritt: "\(welche): iOS fragt", frist: 60)
        }
        if !gefragt {
            XCTFail("\(welche): iOS hat nicht gefragt")
            _ = tippe("Später", in: app, schritt: "\(welche): ohne Mitteilungen weiter")
        }
        beginnt(app, mit: "Stand jetzt", "\(welche) ist eingerichtet")
        erlaubt(app, "\(welche) darf Mitteilungen schicken")
    }

    /// Sind die Mitteilungen nicht fertig eingeschaltet, steht dazu eine Karte auf der Startseite. „Einen Moment“ und „Fast geschafft“ heißen: von iOS
    /// erlaubt, nur die Anmeldung bei Apple fehlt noch. Im Simulator geht die nie.
    func erlaubt(_ app: XCUIApplication, _ was: String) {
        let karten = app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@ OR label BEGINSWITH %@", "Mitteilungen einschalten", "Fast geschafft"))
        let ende = Date().addingTimeInterval(10)
        var karte = "keine Karte"
        repeat {
            if let s = try? karten.firstMatch.snapshot() { karte = s.label; break }
            warte(1)
        } while Date() < ende
        let gut = karte == "keine Karte" || karte.hasPrefix("Fast geschafft") || karte.contains("Einen Moment")
        print("SCHRITT \(gut ? "✅" : "❌") \(was): „\(karte)“")
        if !gut { XCTFail(was) }
    }

    /// Wie bei allen, die die App schon haben: Sie liegt mit altem Symbol auf dem Home-Bildschirm und ist eingerichtet. Dann erscheint eine
    /// Fassung mit neuem Symbol, und die App wird noch einmal hinzugefügt. Zuletzt wird die alte gelöscht.
    func testNebenDerAltenApp() throws {
        continueAfterFailure = true
        let app = XCUIApplication(bundleIdentifier: "com.apple.webapp")
        oeffneLink()
        guard zumHomeBildschirm(), let alt = symbole(1).first else { return XCTFail("Altes Symbol fehlt") }
        antippen(alt)
        richteEin(app, "Die alte App")
        warte(3)
        app.terminate()

        bitte("fassung.neu")
        oeffneLink()
        guard zumHomeBildschirm() else { return }
        let alle = symbole(2)
        print("SCHRITT … Symbole der App auf dem Home-Bildschirm: \(alle.count)")
        guard let neu = alle.first(where: { hypot($0.x - alt.x, $0.y - alt.y) > 20 }) else { return XCTFail("Kein zweites Symbol") }
        antippen(neu)
        print("SCHRITT ✅ Neues Symbol öffnen: „Signale“ bei \(Int(neu.x)), \(Int(neu.y))")
        beginnt(app, mit: "Passt!", "Die neue App ist leer und kennt den Code")
        foto("neue_app")
        richteEin(app, "Die neue App")
        warte(3)
        app.terminate()
        warte(2)
        antippen(alt)
        beginnt(app, mit: "Stand jetzt", "Die alte App ist noch eingerichtet")
        erlaubt(app, "Die alte App darf weiter Mitteilungen schicken")
        app.terminate()
        warte(5)
        foto("beide")

        system.coordinate(withNormalizedOffset: .zero).withOffset(CGVector(dx: alt.x, dy: alt.y)).press(forDuration: 1.5)
        warte(2)
        foto("gedrueckt")
        _ = tippe("App entfernen", "App löschen", "Web-App löschen", "Lesezeichen löschen", in: system, schritt: "Alte App löschen", frist: 10)
        for _ in 1...2 {   // iOS fragt nach
            warte(3)
            foto("nachfrage")
            guard let ja = finde(["Löschen", "App löschen"], in: system, frist: 6) else { break }
            antippen(ja.mitte)
            print("SCHRITT ✅ „\(ja.name)“ angetippt")
        }
        let uebrig = symbole(1)
        print("SCHRITT \(uebrig.count == 1 ? "✅" : "❌") Symbole nach dem Löschen: \(uebrig.count)")
        XCTAssertEqual(uebrig.count, 1)
        antippen(uebrig.last ?? neu)
        beginnt(app, mit: "Stand jetzt", "Die neue App ist auch ohne die alte noch eingerichtet")
        erlaubt(app, "Die neue App darf auch ohne die alte Mitteilungen schicken")
        foto("nur_noch_neu")
    }
}
