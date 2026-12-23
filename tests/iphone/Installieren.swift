import XCTest

/// Macht im iPhone-Simulator genau das, was du auf dem Handy machst: Seite in Safari öffnen, zum Home-Bildschirm
/// hinzufügen, öffnen, Mitteilungen erlauben, einen eigenen Kauf eintragen. Der Code steckt im Link und soll von selbst
/// mitkommen. Von jedem Schritt gibt es ein Bild.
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

    struct Fund { let name: String; let mitte: CGPoint }

    /// Das Bild macht das Programm auf dem Mac (app_iphone.py), hier wird nur darum gebeten: Ist der Simulator gerade zu
    /// langsam für ein Bild, würde der Test sonst abbrechen.
    func foto(_ name: String) {
        nr += 1
        let bitte = URL(fileURLWithPath: umgebung["BILDER"]!).appendingPathComponent("\(nr)_\(name).bitte")
        try? Data().write(to: bitte)
        let ende = Date().addingTimeInterval(70)
        while FileManager.default.fileExists(atPath: bitte.path), Date() < ende { warte(0.3) }
    }

    func warte(_ sekunden: TimeInterval) { Thread.sleep(forTimeInterval: sekunden) }

    /// Ein einziger Schnappschuss je Versuch. Safari ist im Simulator oft lange beschäftigt, und eine normale
    /// Rückfrage („exists“, „isHittable“, „tap“) würde dann den ganzen Test abbrechen.
    func finde(_ namen: [String], in app: XCUIApplication, frist: TimeInterval = 20) -> Fund? {
        let ende = Date().addingTimeInterval(frist)
        let wahl = NSCompoundPredicate(orPredicateWithSubpredicates: namen.map { NSPredicate(format: "label ==[c] %@ OR identifier ==[c] %@", $0, $0) })
        repeat {
            if let s = try? app.descendants(matching: .any).matching(wahl).firstMatch.snapshot(), s.frame.width > 0 {
                return Fund(name: s.label, mitte: CGPoint(x: s.frame.midX, y: s.frame.midY))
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

    // MARK: „Dein Schein“ mit Fingertipps, Tastatur und Zwischenablage

    /// Etwas in die Zwischenablage legen, als hättest du es in Trade Republic kopiert. Das macht das Programm auf dem Mac.
    func kopiere(_ text: String) {
        let bitte = URL(fileURLWithPath: umgebung["BILDER"]!).appendingPathComponent("zwischenablage.kopieren")
        try? Data(text.utf8).write(to: bitte, options: .atomic)
        let ende = Date().addingTimeInterval(70)
        while FileManager.default.fileExists(atPath: bitte.path), Date() < ende { warte(0.3) }
    }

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
        kopiere(long)
        guard tippeImBild("Einfügen", in: app, schritt: "Einfügen") else { return }
        warte(3)
        foto("schein_einfuegen")
        _ = tippe("Einsetzen", "Paste", in: app, schritt: "Einsetzen", frist: 10)   // iOS fragt nach
        erwarte(long, inFeld: isin, app: app)
        if (feld(isin, in: app, frist: 3)?.value as? String) != long {   // damit die nächsten Schritte trotzdem etwas zeigen
            schreibe(String(repeating: XCUIKeyboardKey.delete.rawValue, count: 40) + long + "\n", inFeld: isin, app: app, erwartet: long)
        }
        erwarte("138,87", inFeld: "Knock-out ($)", app: app)
        erwarte("50", inFeld: "Hebel (ungefähr)", app: app)
        foto("schein_gefunden")
        schreibe("20", inFeld: "Einsatz (€)", app: app, erwartet: "20")   // ersetzt, was schon dasteht
        foto("schein_einsatz")
        guard tippeImBild("✅ Ich bin drin", in: app, schritt: "Ich bin drin") else { return }
        let drin = finde(["❌ Bin raus"], in: app, frist: 60) != nil
        print("SCHRITT \(drin ? "✅" : "❌") Kauf eingetragen")
        if !drin { XCTFail("Kauf nicht eingetragen") }
        warte(2)
        foto("schein_drin")
        guard tippeImBild("❌ Bin raus", in: app, schritt: "Bin raus") else { return }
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

    func testAufDenHomeBildschirm() throws {
        continueAfterFailure = true
        XCUIDevice.shared.system.open(URL(string: umgebung["ADRESSE"]!)!)
        XCTAssertNotNil(finde(["Hol dir die App"], in: safari, frist: 180), "Seite nicht geladen")
        warte(25)   // bis die Seite ganz fertig ist, sonst geht das Menü wieder zu
        if let hinweis = finde(["Schließen", "Close"], in: safari, frist: 3) { antippen(hinweis.mitte) }
        warte(2)
        foto("safari")
        _ = tippe("Code kopieren, falls die App danach fragt", in: safari, schritt: "Zur Sicherheit kopieren", frist: 10)
        warte(4)
        if finde(["Teilen", "ShareButton"], in: safari, frist: 2) == nil {
            guard tippe("Weitere", "MoreMenuButton", "More", in: safari, schritt: "Drei Punkte") else { return XCTFail("Menü") }
            warte(4)
            foto("menue")
        }
        guard tippe("Teilen", "ShareButton", "Share", in: safari, schritt: "Teilen") else { return XCTFail("Teilen") }
        // Das Teilen-Menü lädt im Simulator sehr lange. Erst wenn es da ist, lässt es sich ganz nach oben ziehen.
        _ = finde(["Kopieren", "Copy"], in: safari, frist: 240)
        warte(8)
        foto("teilen")
        var gefunden: Fund?
        for _ in 1...5 where gefunden == nil {
            wischeHoch()
            warte(6)
            gefunden = finde(["Zum Home-Bildschirm", "Add to Home Screen"], in: safari, frist: 15)
        }
        foto("teilen_ganz")
        guard let ziel = gefunden else {
            print("SCHRITT ❌ Zum Home-Bildschirm: nicht gefunden. Zu sehen ist:\n\(safari.debugDescription)")
            return XCTFail("Zum Home-Bildschirm")
        }
        antippen(CGPoint(x: ziel.mitte.x, y: ziel.mitte.y + menueOben))
        print("SCHRITT ✅ „\(ziel.name)“ angetippt")
        warte(25)
        foto("hinzufuegen")
        // Auch hier ist nicht sicher, ab wo die Stellen zählen: erst wie angegeben tippen, und wenn der Knopf noch da ist, tiefer
        for versatz in [0, menueOben] {
            guard let knopf = finde(["Hinzufügen", "Add"], in: safari, frist: versatz == 0 ? 60 : 15) else {
                if versatz > 0 { break }   // weg, also hat es geklappt
                print("SCHRITT ❌ Hinzufügen: nicht gefunden. Zu sehen ist:\n\(safari.debugDescription)")
                foto("fehlt_hinzufuegen")
                return XCTFail("Hinzufügen")
            }
            antippen(CGPoint(x: knopf.mitte.x, y: knopf.mitte.y + versatz))
            print("SCHRITT ✅ „\(knopf.name)“ angetippt bei \(Int(knopf.mitte.x)), \(Int(knopf.mitte.y + versatz))")
            warte(10)
        }
        warte(5)
        foto("home")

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
        if !tippe("Erlauben", "Allow", in: system, schritt: "Erlauben", frist: 150) {
            XCTFail("iOS hat nicht gefragt")
            _ = tippe("Später", in: app, schritt: "Später")   // die übrigen Schritte sollen trotzdem etwas zeigen
        }
        warte(12)
        foto("danach")
        XCTAssertNotNil(finde(["Stand jetzt"], in: app, frist: 40), "Startseite")
        warte(3)
        foto("start")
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
}
