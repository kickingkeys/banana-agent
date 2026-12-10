from playwright.sync_api import sync_playwright

args = [
    "--no-sandbox",
    "--use-angle=metal",
    "--ignore-gpu-blocklist",
    "--enable-unsafe-swiftshader",
]

with sync_playwright() as pw:
    b = pw.chromium.launch(
        headless=True, args=args
    )
    p = b.new_context(
        viewport={"width": 1280, "height": 720}
    ).new_page()
    p.goto("https://www.tldraw.com")
    p.wait_for_timeout(3500)
    p.mouse.click(640, 360)
    p.keyboard.press("d")

    def draw(pts):
        p.mouse.move(pts[0][0], pts[0][1])
        p.mouse.down()
        for x, y in pts[1:]:
            p.mouse.move(x, y, steps=6)
        p.mouse.up()

    # HELLO on y=210..310
    draw([(150, 210), (150, 310)])
    draw([(150, 260), (190, 260)])
    draw([(190, 210), (190, 310)])
    draw([(220, 210), (220, 310), (250, 310)])
    draw([(220, 210), (250, 210)])
    draw([(220, 260), (245, 260)])
    draw([(280, 210), (280, 310), (310, 310)])
    draw([(340, 210), (340, 310), (370, 310)])
    draw([(400, 210), (430, 210), (430, 310), (400, 210)])

    # WORLD on y=380..480
    draw([(150, 380), (165, 480), (180, 420), (195, 480), (210, 380)])
    draw([(230, 380), (260, 380), (260, 480), (230, 480), (230, 380)])
    draw([(280, 480), (280, 380), (310, 380), (310, 430), (280, 430), (310, 480)])
    draw([(340, 380), (340, 480), (370, 480)])
    draw([(400, 380), (400, 480), (430, 450), (430, 410), (400, 380)])

    p.wait_for_timeout(1000)
    p.screenshot(path="tldraw_hello.png")
    b.close()
