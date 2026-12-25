"""Compare package, SDK and reported versions without contacting a realm."""

import juicebox


def main() -> None:
    realm = juicebox.Realm("0102030405060708090a0b0c0d0e0f10", "https://realm.example/")
    config = juicebox.Configuration([realm], register_threshold=1, recover_threshold=1)
    default = juicebox.JuiceboxClient(config)
    custom = juicebox.JuiceboxClient(config, version_override="0.4.0")

    print("Python package:", juicebox.__version__)
    print("Linked SDK:", juicebox.get_sdk_version())
    print("Default client reports:", default.reported_version)
    print("Custom client reports:", custom.reported_version)


if __name__ == "__main__":
    main()
