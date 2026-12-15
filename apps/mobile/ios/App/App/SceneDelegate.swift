import UIKit
import Capacitor

class SceneDelegate: UIResponder, UIWindowSceneDelegate {
    var window: UIWindow?

    func scene(_ scene: UIScene, willConnectTo session: UISceneSession, options connectionOptions: UIScene.ConnectionOptions) {
        guard let windowScene = scene as? UIWindowScene else { return }

        let main = MainViewController()
        window = UIWindow(windowScene: windowScene)
        window?.rootViewController = main
        window?.makeKeyAndVisible()

        SceneDelegateProxy.shared.scene(scene, willConnectTo: session, options: connectionOptions)
        // Started by a pairing link (the system camera scanned the QR code).
        if let link = connectionOptions.urlContexts.map(\.url).first(where: MainViewController.isPairingLink) {
            main.openPairingLink(link)
        }
    }

    func scene(_ scene: UIScene, openURLContexts URLContexts: Set<UIOpenURLContext>) {
        SceneDelegateProxy.shared.scene(scene, openURLContexts: URLContexts)
        // A pairing link while the app runs: whatever page is open, go to the connect page with it.
        if let link = URLContexts.map(\.url).first(where: MainViewController.isPairingLink) {
            (window?.rootViewController as? MainViewController)?.openPairingLink(link)
        }
    }

    func scene(_ scene: UIScene, continue userActivity: NSUserActivity) {
        SceneDelegateProxy.shared.scene(scene, continue: userActivity)
    }
}

/// The web view that shows the connected server's phone app. Swiping from the left edge goes back a
/// page, as in Safari.
class MainViewController: CAPBridgeViewController {
    override func capacitorDidLoad() {
        webView?.allowsBackForwardNavigationGestures = true
    }

    /// thingprism://pair?server=…&code=… (the QR code on 设置 → 个人 → 手机 App).
    static func isPairingLink(_ url: URL) -> Bool {
        url.scheme?.lowercased() == "thingprism"
    }

    /// Open the app's own connect page (www/index.html) with the link; it checks the server and
    /// signs in there. The app keeps no product logic: this only routes the link.
    func openPairingLink(_ link: URL) {
        let encoded = link.absoluteString.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? ""
        guard let page = URL(string: "capacitor://localhost/index.html?link=\(encoded)") else { return }
        loadViewIfNeeded()
        webView?.load(URLRequest(url: page))
    }
}
