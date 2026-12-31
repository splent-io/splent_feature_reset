/*
 * ATTENTION: The "eval" devtool has been used (maybe by default in mode: "development").
 * This devtool is neither made for production nor for readable output files.
 * It uses "eval()" calls to create a separate source file in the browser devtools.
 * If you are trying to read the output file, select a different devtool (https://webpack.js.org/configuration/devtool/)
 * or disable the default devtool with "devtool: false".
 * If you are looking for production-ready output files, see mode: "production" (https://webpack.js.org/configuration/mode/).
 */
/******/ (() => { // webpackBootstrap
/******/ 	var __webpack_modules__ = ({

/***/ "../../tmp/wp/js/scripts.js"
/*!**********************************!*\
  !*** ../../tmp/wp/js/scripts.js ***!
  \**********************************/
() {

eval("{// Says that the two passwords differ on the field itself, before the form is\n// sent. The server checks it again. The button stays on: one that is off\n// without a word leaves the reader guessing.\ndocument.addEventListener('DOMContentLoaded', function () {\n    var form = document.getElementById('reset_password_form');\n    if (!form) {\n        return;\n    }\n    var password = document.getElementById('password');\n    var confirmation = document.getElementById('confirm_password');\n\n    function compare() {\n        var differ = confirmation.value && password.value !== confirmation.value;\n        confirmation.setCustomValidity(differ ? confirmation.dataset.mismatch : '');\n    }\n\n    password.addEventListener('input', compare);\n    confirmation.addEventListener('input', compare);\n});\n\n\n//# sourceURL=webpack://splent_marketplace_app/../../tmp/wp/js/scripts.js?\n}");

/***/ }

/******/ 	});
/************************************************************************/
/******/ 	
/******/ 	// startup
/******/ 	// Load entry module and return exports
/******/ 	// This entry module can't be inlined because the eval devtool is used.
/******/ 	let __webpack_exports__ = {};
/******/ 	__webpack_modules__["../../tmp/wp/js/scripts.js"]();
/******/ 	
/******/ })()
;