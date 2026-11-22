const fs = require('fs');
const path = require('path');
const { withAndroidManifest, withAppBuildGradle, withDangerousMod } = require('expo/config-plugins');

const NETWORK_SECURITY_XML = `<?xml version="1.0" encoding="utf-8"?>
<network-security-config>
  <base-config cleartextTrafficPermitted="false" />
  <domain-config cleartextTrafficPermitted="true">
    <domain includeSubdomains="false">127.0.0.1</domain>
    <domain includeSubdomains="false">localhost</domain>
    <domain includeSubdomains="false">10.0.2.2</domain>
  </domain-config>
</network-security-config>
`;

const WINDOWS_CMAKE_SNIPPET = `    if (System.properties['os.name'].toLowerCase().contains('windows')) {
        externalNativeBuild {
            cmake {
                version "4.1.2"
            }
        }
    }`;

/**
 * Allows plain HTTP exclusively for local loopback hosts used via `adb reverse` or emulator bridge,
 * while enforcing HTTPS (`cleartextTrafficPermitted="false"`) for all remote origins, and pins
 * CMake 4.1.2 (Ninja 1.12+ with Windows LongPath support) when building on Windows hosts.
 */
function withLocalDevNetworkSecurity(config) {
  config = withAndroidManifest(config, (cfg) => {
    const app = cfg.modResults.manifest.application?.[0];
    if (app) {
      app.$['android:networkSecurityConfig'] = '@xml/network_security_config';
    }
    return cfg;
  });

  config = withAppBuildGradle(config, (cfg) => {
    if (!cfg.modResults.contents.includes('version "4.1.2"')) {
      cfg.modResults.contents = cfg.modResults.contents.replace(
        "    namespace 'com.taxpilot.app'",
        `    namespace 'com.taxpilot.app'\n${WINDOWS_CMAKE_SNIPPET}`,
      );
    }
    return cfg;
  });

  config = withDangerousMod(config, [
    'android',
    async (cfg) => {
      const xmlDir = path.join(
        cfg.modRequest.platformProjectRoot,
        'app',
        'src',
        'main',
        'res',
        'xml',
      );
      fs.mkdirSync(xmlDir, { recursive: true });
      fs.writeFileSync(path.join(xmlDir, 'network_security_config.xml'), NETWORK_SECURITY_XML, 'utf8');
      return cfg;
    },
  ]);

  return config;
}

module.exports = withLocalDevNetworkSecurity;
