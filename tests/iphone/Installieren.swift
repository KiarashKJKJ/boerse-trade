import XCTest

/// Macht im iPhone-Simulator genau das, was du auf dem Handy machst: Seite in Safari öffnen, zum Home-Bildschirm
/// hinzufügen, öffnen, Mitteilungen erlauben. Der Code steckt im Link und soll von selbst mitkommen. Von jedem
/// Schritt gibt es ein Bild.
final class Installieren: XCTestCase {
    let umgebung = ProcessInfo.processInfo.environment
    let safari = XCUIApplication(bundleIdentifier: "com.apple.mobilesafari")
    let system = XCUIApplication(bundleIdentifier: "com.apple.springboard")
    var nr = 20

    struct Fund { let name: String; let mitte: CGPoint }

    func foto(_ name: String) {
        nr += 1
        let ziel = URL(fileURLWithPath: umgebung["BILDER"] ?? NSTemporaryDirectory()).appendingPathComponent("\(nr)_\(name).png")
        try? XCUIScreen.main.screenshot().pngRepresentation.write(to: ziel)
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

    func sichtbar(_ fund: Fund) -> Bool { fund.mitte.y > 40 && fund.mitte.y < UIScreen.main.bounds.height - 30 }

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

    func testAufDenHomeBildschirm() throws {
        continueAfterFailure = true
        XCUIDevice.shared.system.open(URL(string: umgebung["ADRESSE"]!)!)
        XCTAssertNotNil(finde(["Hol dir die App"], in: safari, frist: 90), "Seite nicht geladen")
        warte(25)   // bis die Seite ganz fertig ist, sonst geht das Menü wieder zu
        if let hinweis = finde(["Schließen", "Close"], in: safari, frist: 3) { antippen(hinweis.mitte) }
        warte(2)
        foto("safari")
        if finde(["Teilen", "ShareButton"], in: safari, frist: 2) == nil {
            guard tippe("Weitere", "MoreMenuButton", "More", in: safari, schritt: "Drei Punkte") else { return XCTFail("Menü") }
            warte(4)
            foto("menue")
        }
        guard tippe("Teilen", "ShareButton", "Share", in: safari, schritt: "Teilen") else { return XCTFail("Teilen") }
        warte(30)   // das Teilen-Menü lädt im Simulator sehr lange
        foto("teilen")
        var ziel: Fund?
        for versuch in 0..<6 {
            ziel = finde(["Zum Home-Bildschirm", "Add to Home Screen"], in: safari, frist: versuch == 0 ? 60 : 10)
            if let z = ziel, sichtbar(z) { break }
            if let mehr = finde(["Mehr anzeigen", "View More"], in: safari, frist: 4), sichtbar(mehr) {
                antippen(mehr.mitte)
                print("SCHRITT ✅ „\(mehr.name)“ im Teilen-Menü")
            } else {
                wischeHoch()
                print("SCHRITT ✅ Im Teilen-Menü nach unten geblättert")
            }
            warte(6)
            foto("teilen_weiter")
        }
        guard tippe("Zum Home-Bildschirm", "Add to Home Screen", in: safari, schritt: "Zum Home-Bildschirm") else { return XCTFail("Zum Home-Bildschirm") }
        warte(25)
        foto("hinzufuegen")
        guard tippe("Hinzufügen", "Add", in: safari, schritt: "Hinzufügen") else { return XCTFail("Hinzufügen") }
        warte(15)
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
            let feld = app.textFields.firstMatch
            guard feld.waitForExistence(timeout: 10) else { return XCTFail("Code-Feld") }
            feld.tap()
            feld.typeText(umgebung["CODE"]!)
            foto("code")
            guard tippe("Weiter", in: app, schritt: "Code eingegeben") else { return XCTFail("Weiter") }
            guard finde(["Passt!"], in: app, frist: 90) != nil else { foto("code_falsch"); return XCTFail("Code nicht angenommen") }
        }
        foto("passt")
        guard tippe("Mitteilungen erlauben", in: app, schritt: "Mitteilungen erlauben") else { return XCTFail("Mitteilungen") }
        warte(5)
        foto("frage")
        _ = tippe("Erlauben", "Allow", in: system, schritt: "Erlauben")
        warte(12)
        foto("danach")
        XCTAssertNotNil(finde(["Stand jetzt"], in: app, frist: 40), "Startseite")
        warte(3)
        foto("start")
        wischeHoch()
        warte(3)
        foto("start_unten")
        antippen(CGPoint(x: UIScreen.main.bounds.midX, y: UIScreen.main.bounds.height * 0.42))
        warte(4)
        foto("meldung_offen")   // muss oben beginnen
        _ = tippe("Zurück", in: app, schritt: "Zurück")
        warte(3)
        foto("zurueck")         // wieder an derselben Stelle
        _ = tippe("Aktien", in: app, schritt: "Aktien")
        warte(3)
        foto("aktien")
        _ = tippe("Mehr", in: app, schritt: "Mehr")
        warte(3)
        foto("mehr")
        XCUIDevice.shared.press(.home)
        warte(3)
        foto("ende")
    }
}
