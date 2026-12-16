const path = require('path');
const webpack = require('webpack');
const HtmlWebpackPlugin = require('html-webpack-plugin');

module.exports = {
  mode: 'development',
  entry: './src/index.tsx',
  output: {
    path: path.resolve(__dirname, 'dist'),
    filename: 'bundle.js',
    publicPath: '/',
  },
  cache: {
    type: 'filesystem',
  },
  // Tek bundle bilinçli (SPA + büyük plotly); boyut uyarıları build'i gürültülü yapmasın
  performance: {
    hints: false,
  },
  resolve: {
    extensions: ['.ts', '.tsx', '.js', '.jsx'],
    alias: {
      '@': path.resolve(__dirname, 'src'),
      // react-plotly.js, Webpack 5 ve plotly.js'in "exports" alanı yüzünden
      // 'plotly.js/dist/plotly' alt yolunu bulamazsa, ana modüle yönlendir
      'plotly.js/dist/plotly': 'plotly.js',
    },
  },
  module: {
    rules: [
      {
        test: /\.tsx?$/,
        use: {
          loader: 'ts-loader',
          options: {
            // Geliştirme sırasında yalnızca transpile et, tam type-check'i
            // ayrı script ile (npm run type-check) çalıştırabiliriz.
            transpileOnly: true,
          },
        },
        exclude: /node_modules/,
      },
      {
        // Plotly'nin büyük dist bundle'ı için Babel kullan
        test: /\.js$/,
        include: /node_modules[\\/]plotly\.js[\\/]/,
        use: {
          loader: 'babel-loader',
          options: {
            presets: ['@babel/preset-env'],
          },
        },
      },
      {
        test: /\.css$/,
        use: ['style-loader', 'css-loader'],
      },
    ],
  },
  plugins: [
    new HtmlWebpackPlugin({
      template: './public/index.html',
    }),
    new webpack.DefinePlugin({
      'process.env.REACT_APP_API_URL': JSON.stringify(process.env.REACT_APP_API_URL || '/api/v1'),
      'process.env.REACT_APP_BACKEND_PORT': JSON.stringify(process.env.REACT_APP_BACKEND_PORT || '8000'),
      'process.env.REACT_APP_FRONTEND_PORT': JSON.stringify(process.env.REACT_APP_FRONTEND_PORT || '3000'),
      'process.env.REACT_APP_GRAFANA_PORT': JSON.stringify(process.env.REACT_APP_GRAFANA_PORT || '3001'),
      'process.env.REACT_APP_HOSTNAME': JSON.stringify(process.env.REACT_APP_HOSTNAME || ''),
      'process.env.REACT_APP_IP': JSON.stringify(process.env.REACT_APP_IP || ''),
      'process.env.REACT_APP_DOMAIN': JSON.stringify(process.env.REACT_APP_DOMAIN || ''),
    }),
  ],
  devServer: {
    port: 3000,
    host: '0.0.0.0',
    historyApiFallback: true,
    allowedHosts: 'all',
    compress: true,
    hot: true,
    liveReload: true,
    client: {
      overlay: {
        errors: true,
        warnings: false,
        runtimeErrors: (error) => {
          // Suppress ResizeObserver errors
          if (error.message && error.message.includes('ResizeObserver')) {
            return false;
          }
          return true;
        },
      },
    },
    proxy: {
      '/api': {
        target: 'http://fastapi-backend:8000',
        changeOrigin: true,
        secure: false,
        logLevel: 'info',
        timeout: 30000,
      },
    },
  },
};

