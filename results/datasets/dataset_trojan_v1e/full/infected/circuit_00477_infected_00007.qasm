OPENQASM 2.0;
include "qelib1.inc";
qreg q[4];
ccx q[0],q[1],q[3];
cx q[0],q[1];
u(pi/2,0,pi) q[0];
ccx q[1],q[2],q[3];
cx q[1],q[2];
