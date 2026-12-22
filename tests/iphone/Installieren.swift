import XCTest

/// Macht im iPhone-Simulator genau das, was du auf dem Handy machst: Seite in Safari öffnen, zum Home-Bildschirm
/// hinzufügen, öffnen, Mitteilungen erlauben. Der Code steckt im Link und soll von selbst mitkommen. Von jedem
/// Schritt gibt es ein Bild.
final class Installieren: XCTestCase {
    let umgebung = ProcessInfo.processInfo.environment
    let safari = XCUIApplication(bundleIdentifier: "com.apple.mobilesafari")
    let system = XCUIApplication(bundleIdentifier: "com.apple.springboard")
    var nr = 20

    func foto(_ name: String) {
        nr += 1
        let ziel = URL(fileURLWithPath: umgebung["BILDER"] ?? NSTemporaryDirectory()).appendingPathComponent("\(nr)_\(name).png")
        try? XCUIScreen.main.screenshot().pngRepresentation.write(to: ziel)
    }

    func finde(_ namen: String..., in app: XCUIApplication, frist: TimeInterval = 20) -> XCUIElement? {
        let ende = Date().addingTimeInterval(frist)
        repeat {
            for name in namen {
                let treffer = app.descendants(matching: .any).matching(NSPredicate(format: "label ==[c] %@ OR identifier ==[c] %@", name, name)).firstMatch
                if treffer.exists { return treffer }
            }
            Thread.sleep(forTimeInterval: 0.5)
        } while Date() < ende
        return nil
    }

    /// Antippen. Ist der Knopf nicht da, wird gezeigt, was es stattdessen gibt.
    func tippe(_ namen: String..., in app: XCUIApplication, schritt: String) -> Bool {
        for name in namen {
            if let knopf = finde(name, in: app, frist: name == namen.last ? 20 : 4) {
                if knopf.isHittable { knopf.tap() } else { knopf.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).tap() }
                print("SCHRITT ✅ \(schritt): „\(knopf.label)“ (\(knopf.identifier))")
                return true
            }
        }
        print("SCHRITT ❌ \(schritt): nicht gefunden. Zu sehen ist:\n\(app.debugDescription)")
        foto("fehlt_\(schritt)")
        return false
    }

    func testAufDenHomeBildschirm() throws {
        continueAfterFailure = true
        XCUIDevice.shared.system.open(URL(string: umgebung["ADRESSE"]!)!)
        XCTAssertNotNil(finde("Hol dir die App", in: safari, frist: 90), "Seite nicht geladen")
        if let hinweis = finde("Schließen", "Close", in: safari, frist: 3) { hinweis.tap() }
        foto("safari")
        if finde("Teilen", "ShareButton", in: safari, frist: 2) == nil {
            guard tippe("Weitere", "MoreMenuButton", "Mehr", "More", in: safari, schritt: "Drei Punkte") else { return XCTFail("Menü") }
            Thread.sleep(forTimeInterval: 1.5)
            foto("menue")
        }
        guard tippe("Teilen", "ShareButton", "Share", in: safari, schritt: "Teilen") else { return XCTFail("Teilen") }
        // Das Teilen-Menü lädt im Simulator sehr lange. Fragt man vorher nach, bricht der Test ab („main thread busy“).
        for i in 1...4 {
            Thread.sleep(forTimeInterval: 20)
            if i == 1 || i == 4 { foto("teilen") }
        }
        if finde("Zum Home-Bildschirm", in: safari, frist: 3) == nil {
            safari.swipeUp()
            Thread.sleep(forTimeInterval: 1.5)
            foto("teilen_gescrollt")
        }
        if finde("Zum Home-Bildschirm", in: safari, frist: 3) == nil {
            _ = tippe("Mehr anzeigen", "Mehr", "Weitere", in: safari, schritt: "Mehr im Teilen-Menü")
            Thread.sleep(forTimeInterval: 2)
            foto("teilen_mehr")
        }
        guard tippe("Zum Home-Bildschirm", "Add to Home Screen", in: safari, schritt: "Zum Home-Bildschirm") else { return XCTFail("Zum Home-Bildschirm") }
        Thread.sleep(forTimeInterval: 25)
        foto("hinzufuegen")
        guard tippe("Hinzufügen", "Add", in: safari, schritt: "Hinzufügen") else { return XCTFail("Hinzufügen") }
        Thread.sleep(forTimeInterval: 15)
        foto("home")

        let symbol = system.icons["Signale"]
        XCTAssertTrue(symbol.waitForExistence(timeout: 15), "Symbol fehlt")
        symbol.tap()
        Thread.sleep(forTimeInterval: 20)
        foto("app_geoeffnet")
        let app = XCUIApplication(bundleIdentifier: "com.apple.webapp")
        if finde("Passt!", "Willkommen!", in: app, frist: 90)?.label == "Passt!" {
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
            guard finde("Passt!", in: app, frist: 90) != nil else { foto("code_falsch"); return XCTFail("Code nicht angenommen") }
        }
        foto("passt")
        guard tippe("Mitteilungen erlauben", in: app, schritt: "Mitteilungen erlauben") else { return XCTFail("Mitteilungen") }
        Thread.sleep(forTimeInterval: 2)
        foto("frage")
        _ = tippe("Erlauben", "Allow", in: system, schritt: "Erlauben")
        Thread.sleep(forTimeInterval: 8)
        foto("danach")
        XCTAssertNotNil(finde("Stand jetzt", in: app, frist: 30), "Startseite")
        Thread.sleep(forTimeInterval: 2)
        foto("start")
        _ = tippe("Aktien", in: app, schritt: "Aktien")
        Thread.sleep(forTimeInterval: 2)
        foto("aktien")
        _ = tippe("Mehr", in: app, schritt: "Mehr")
        Thread.sleep(forTimeInterval: 2)
        foto("mehr")
        XCUIDevice.shared.press(.home)
        Thread.sleep(forTimeInterval: 2)
        foto("ende")
    }
}
