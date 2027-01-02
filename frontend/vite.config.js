import { defineConfig } from "vite"
import vue from "@vitejs/plugin-vue"
import { VitePWA } from "vite-plugin-pwa"
import frappeui from "frappe-ui/vite"

import path from "path"
import fs from "fs"

export default defineConfig({
	server: {
		// site hostnames resolve to 127.0.0.1; vite's default `localhost` can bind only ::1 on macOS
		host: "127.0.0.1",
		// vite allows localhost, *.localhost and IP addresses by default
		allowedHosts: getSiteNames(),
		port: 8080,
		proxy: getProxyOptions(),
	},
	plugins: [
		vue(),
		frappeui(),
		VitePWA({
			registerType: "autoUpdate",
			strategies: "injectManifest",
			injectRegister: null,
			devOptions: {
				enabled: true,
			},
			//// Neoffice — upstream's manifest (its brand's name and icons) is not built: the page names the one
			//// neoffice_theme serves, with our icons and the name in the reader's language (neoffice_theme/home_screen.py).
			manifest: false,
		}),
	],
	resolve: {
		alias: {
			"@": path.resolve(__dirname, "src"),
		},
	},
	build: {
		outDir: "../hrms/public/frontend",
		emptyOutDir: true,
		target: "es2015",
		commonjsOptions: {
			include: [/tailwind.config.js/, /node_modules/],
		},
		//// Neoffice — upstream ships sourcemap: true. The build is committed on this branch
		//// (commit-the-build), and the maps tripled the weight of the committed assets.
		sourcemap: false,
		rollupOptions: {
			//// Neoffice — added: rollup's default parallelism exhausted the CI runner. The
			//// `external` list below keeps the bench-only imports out of a standalone build.
			maxParallelFileOps: 2,
			// Ignore Frappe bench-specific imports that don't exist in standalone builds
			external: [
				/common_site_config\.json/,
				/\.\.\/\.\.\/\.\.\/frappe\//,  // Frappe core dependencies
			],
			output: {
				manualChunks: {
					"frappe-ui": ["frappe-ui"],
				},
			},
		},
	},
	optimizeDeps: {
		include: [
			"frappe-ui > feather-icons",
			"showdown",
			"tailwind.config.js",
			"engine.io-client",
		],
	},
})

function getProxyOptions() {
	const config = getCommonSiteConfig()
	const webserver_port = config ? config.webserver_port : 8000
	if (!config) {
		console.log("No common_site_config.json found, using default port 8000")
	}
	return {
		"^/(app|login|api|assets|files|private)": {
			target: `http://127.0.0.1:${webserver_port}`,
			ws: true,
			router: function (req) {
				const site_name = req.headers.host.split(":")[0]
				console.log(`Proxying ${req.url} to ${site_name}:${webserver_port}`)
				return `http://${site_name}:${webserver_port}`
			},
		},
	}
}

function getCommonSiteConfig() {
	const sitesPath = getSitesPath()
	const configPath = sitesPath && path.join(sitesPath, "common_site_config.json")
	return configPath && fs.existsSync(configPath) ? JSON.parse(fs.readFileSync(configPath)) : null
}

function getSiteNames() {
	const sitesPath = getSitesPath()
	if (!sitesPath) return []
	return fs
		.readdirSync(sitesPath)
		.filter((name) => fs.existsSync(path.join(sitesPath, name, "site_config.json")))
}

function getSitesPath() {
	let currentDir = path.resolve(".")
	// traverse up till we find frappe-bench with sites directory
	while (currentDir !== "/") {
		if (
			fs.existsSync(path.join(currentDir, "sites")) &&
			fs.existsSync(path.join(currentDir, "apps"))
		) {
			return path.join(currentDir, "sites")
		}
		currentDir = path.resolve(currentDir, "..")
	}
	return null
}
